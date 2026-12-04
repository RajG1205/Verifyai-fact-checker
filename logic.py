# Copyright © 2026 Raj Gupta.
# Developed under Mech Labs.
# All rights reserved.

import json
import logging
import os
import re
import hashlib
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("verifyai.logic")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
NEWS_API_KEY = os.getenv("NEWS_API_KEY", "").strip()

try:
    import httpx
except ImportError:
    httpx = None
try:
    import requests
except ImportError:
    requests = None
try:
    from groq import Groq
except ImportError:
    Groq = None
try:
    from tavily import TavilyClient
except ImportError:
    TavilyClient = None
try:
    import feedparser
except ImportError:
    feedparser = None

# Active production Groq models (Llama 3.3 70B Versatile is the flagship; Llama 3.1 8B Instant is fast fallback)
PRIMARY_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
FALLBACK_MODELS = ["llama-3.1-8b-instant", "llama-3.1-70b-versatile"]
MAX_SOURCES = 20
MAX_CLAIM_LENGTH = 1000
_CACHE_MAX_ENTRIES = 500
fact_check_cache = {}

TRUSTED_NEWS = [
    "reuters.com", "bbc.com", "apnews.com", "nytimes.com", "theguardian.com", "aljazeera.com",
    "dw.com", "hindustantimes.com", "washingtonpost.com", "bloomberg.com", "france24.com",
    "npr.org", "wsj.com", "cnbc.com", "factcheck.org", "snopes.com", "politifact.com",
    "fullfact.org", "who.int", "cdc.gov", "nasa.gov", "nature.com", "thehindu.com",
    "indianexpress.com", "time.com", "cnn.com", "forbes.com", "india.gov.in", "pmindia.gov.in",
    "eci.gov.in", "pib.gov.in"
]

NEWS_FEEDS = {
    "World": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"
    ],
    "Business": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    ],
    "Technology": [
        "https://feeds.bbci.co.uk/news/technology/rss.xml"
    ],
    "Science": [
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"
    ],
}

STOP_WORDS = {
    "a","an","the","is","are","was","were","be","been","being","in","on","at","to","for","with","by",
    "about","against","between","into","through","during","before","after","above","below","from","up",
    "down","of","off","over","under","again","further","then","once","here","there","when","where","why",
    "how","all","any","both","each","few","more","most","other","some","such","no","nor","not","only",
    "own","same","so","than","too","very","s","t","can","will","just","don","should","now","did","does",
    "do","has","have","had"
}

groq_client = None
tavily_client = None

if GROQ_API_KEY and Groq is not None:
    try:
        if httpx is not None:
            groq_client = Groq(api_key=GROQ_API_KEY, http_client=httpx.Client(headers={"User-Agent": "VerifyAI/1.0"}))
        else:
            groq_client = Groq(api_key=GROQ_API_KEY)
    except Exception as exc:
        logger.warning("Groq initialization failed: %s", exc)

if TAVILY_API_KEY and TavilyClient is not None:
    try:
        tavily_client = TavilyClient(api_key=TAVILY_API_KEY)
    except Exception as exc:
        logger.warning("Tavily initialization failed: %s", exc)

LIVE_MODE = (tavily_client is not None and groq_client is not None)
logger.info("VerifyAI live mode=%s (Tavily: %s, Groq: %s)", LIVE_MODE, tavily_client is not None, groq_client is not None)


def safe_json(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{.*\}", text, re.S)
        if match:
            try:
                return json.loads(match.group())
            except Exception:
                return None
    return None


def normalize_verdict(verdict):
    if not isinstance(verdict, str):
        return "UNCERTAIN"
    v = verdict.strip().upper()
    if v in {"TRUE", "FALSE", "MISLEADING", "UNCERTAIN"}:
        return v
    if "MISLEAD" in v:
        return "MISLEADING"
    if "FALSE" in v:
        return "FALSE"
    if "TRUE" in v:
        return "TRUE"
    return "UNCERTAIN"


def clean_domain(url):
    try:
        if not url or not isinstance(url, str):
            return ""
        u = url.strip()
        if not u.startswith(("http://", "https://")):
            u = "https://" + u
        host = urlparse(u).netloc.lower().split(":")[0]
        return host.replace("www.", "")
    except Exception:
        return ""


def trusted_domain(url):
    try:
        host = clean_domain(url)
        return any(host == d or host.endswith("." + d) for d in TRUSTED_NEWS) or host.endswith(".gov") or host.endswith(".edu")
    except Exception:
        return False


def relevant_source(content, claim):
    claim_words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", claim) if len(w) > 2 and w.lower() not in STOP_WORDS}
    if not claim_words:
        return True
    source_words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", content or "")}
    return len(claim_words & source_words) >= min(2, len(claim_words))


def extract_claims(text):
    if not text or not isinstance(text, str):
        return []
    cleaned = text.strip()
    if not cleaned:
        return []
    # Split on sentence boundaries (.!? followed by whitespace) or line breaks
    # Avoid splitting on numbers (e.g. 3.5%) by requiring whitespace after punctuation
    raw_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", cleaned) if p.strip()]
    if not raw_parts:
        return [cleaned] if len(cleaned) >= 8 else []

    # Merge abbreviations like 'e.g.', 'i.e.', 'Dr.', 'U.S.' if split accidentally
    merged = []
    abbrevs = ("e.g.", "i.e.", "dr.", "mr.", "mrs.", "ms.", "prof.", "u.s.", "u.k.", "vs.", "inc.", "ltd.")
    for part in raw_parts:
        if merged and any(merged[-1].lower().endswith(abbr) for abbr in abbrevs):
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)

    claims = [p for p in merged if len(p) >= 8]
    return claims[:3] if claims else [cleaned]


def _claim_is_time_sensitive(claim):
    c = claim.lower()
    patterns = [
        r"\b(current|currently|today|now|present|this year|latest|serving|in office)\b",
        r"\b(president|prime minister|pm|chief minister|minister|ceo|governor|leader)\b",
        r"\b(won|wins|lost|elected|appointed|resigned|arrested|died|launched)\b",
    ]
    return any(re.search(p, c) for p in patterns)


def _authoritative_queries(claim):
    q_base = claim[:250].strip()
    q = [q_base, f"fact check {q_base}"]
    c = claim.lower()
    if any(x in c for x in ["prime minister", " pm ", "pm of india", "president of india", "chief minister"]):
        q.append(f"official source {q_base}")
    return q


def search_sources(claim):
    if tavily_client is None:
        return []
    sources = []
    seen = set()
    for query in _authoritative_queries(claim):
        try:
            result = tavily_client.search(query=query, max_results=6, search_depth="basic")
            for item in result.get("results", []):
                url = (item.get("url") or "").strip()
                if not url or url in seen:
                    continue
                content = item.get("content") or ""
                title = item.get("title") or "Source evidence"
                domain = clean_domain(url)
                if trusted_domain(url) or relevant_source(content + " " + title, claim):
                    seen.add(url)
                    sources.append({
                        "title": title,
                        "url": url,
                        "content": content,
                        "domain": domain
                    })
        except Exception as exc:
            logger.warning("Tavily query failed for '%s': %s", query, exc)
    if _claim_is_time_sensitive(claim):
        sources.sort(key=lambda s: 0 if trusted_domain(s["url"]) else 1)
    return sources[:MAX_SOURCES]


def _mock_knowledge_result(claim):
    c = claim.lower()
    if "moon landing" in c or "nasa fake" in c:
        return {
            "verdict": "FALSE",
            "confidence": 99,
            "explanation": "The Apollo Moon landings are extensively documented and supported by decades of physical, observational, and international corroboration. NASA never faked the landings.",
            "highlights": [
                "Apollo landing sites have been photographed by multiple international lunar orbiters including LRO, Chandrayaan-2, and KPLO",
                "382 kilograms of lunar rock and soil samples have been independently verified by scientists worldwide",
                "Retroreflectors deployed on the Moon remain actively used for lunar laser ranging experiments"
            ],
            "quotes": [
                "Apollo 11 landed humans on the Moon on July 20, 1969, with six crewed lunar landings returning extensive samples and telemetry."
            ],
            "trust_analysis": "Consistent with NASA mission archives and independent international scientific records.",
            "sources": [
                {
                    "title": "Apollo 11 Mission Overview",
                    "url": "https://www.nasa.gov/mission/apollo-11/",
                    "domain": "nasa.gov",
                    "content": "Official NASA mission summary of Apollo 11 lunar landing, crew logs, lunar surface experiments, and sample catalog."
                },
                {
                    "title": "Lunar Reconnaissance Orbiter Images Apollo Landing Sites",
                    "url": "https://www.nasa.gov/mission/lro/",
                    "domain": "nasa.gov",
                    "content": "High-resolution orbital imagery confirming the descent stages, astronaut tracks, and scientific experiment packages left on the lunar surface."
                }
            ]
        }
    if "vaccine" in c and "autism" in c:
        return {
            "verdict": "FALSE",
            "confidence": 99,
            "explanation": "Extensive, high-quality epidemiological studies involving millions of children worldwide have repeatedly found no causal link between routine childhood vaccines and autism.",
            "highlights": [
                "Comprehensive global studies spanning millions of children have found no causal relationship",
                "The 1998 Wakefield paper claiming a link was fully retracted due to falsified data and ethical violations",
                "Major global health agencies, including the CDC, WHO, and AAP, unequivocally reject the claim"
            ],
            "quotes": [
                "Careful scientific studies have not shown any link between the MMR vaccine and autism."
            ],
            "trust_analysis": "Consistent with consensus epidemiological reviews by the WHO, CDC, and National Academies of Medicine.",
            "sources": [
                {
                    "title": "Autism and Vaccines - Centers for Disease Control and Prevention",
                    "url": "https://www.cdc.gov/vaccinesafety/concerns/autism.html",
                    "domain": "cdc.gov",
                    "content": "CDC review of extensive scientific research concluding that vaccines do not cause autism."
                },
                {
                    "title": "World Health Organization - Vaccine Safety Q&A",
                    "url": "https://www.who.int/news-room/questions-and-answers/item/vaccines-and-immunization-what-is-vaccination",
                    "domain": "who.int",
                    "content": "WHO guidance summarizing global clinical trials and post-market safety surveillance of routine immunizations."
                }
            ]
        }
    if "5g" in c and ("covid" in c or "coronavirus" in c):
        return {
            "verdict": "FALSE",
            "confidence": 99,
            "explanation": "5G mobile networks use radiofrequency waves that cannot create, host, or transmit biological viruses like SARS-CoV-2. COVID-19 spread globally through respiratory transmission regardless of local 5G presence.",
            "highlights": [
                "Radiofrequency electromagnetic radiation cannot generate biological viruses",
                "COVID-19 circulated heavily in regions with zero 5G infrastructure",
                "Public health authorities and telecommunications regulators confirmed the claim is biologically impossible"
            ],
            "quotes": [
                "Viruses cannot travel on radio waves or mobile networks. COVID-19 spreads through respiratory droplets."
            ],
            "trust_analysis": "Consistent with established principles of virology and physics from WHO and FCC.",
            "sources": [
                {
                    "title": "WHO Mythbusters - 5G mobile networks do not spread COVID-19",
                    "url": "https://www.who.int/emergencies/diseases/novel-coronavirus-2019/advice-for-public/myth-busters",
                    "domain": "who.int",
                    "content": "World Health Organization myth-busting advisory addressing viral claims linking wireless telecommunications to biological viruses."
                }
            ]
        }
    if "flat earth" in c or ("earth" in c and "flat" in c):
        return {
            "verdict": "FALSE",
            "confidence": 100,
            "explanation": "Earth is an oblate spheroid. This is established by millennia of astronomical observations, geodetic measurements, global navigation systems, and thousands of direct space satellite photographs.",
            "highlights": [
                "Satellite orbits and GPS constellations rely on Earth's ellipsoidal gravitational model",
                "Earth casts a curved circular shadow during all lunar eclipses",
                "Varying star constellations are visible at different latitudes"
            ],
            "quotes": [
                "Satellite photographs, geodesy, and centuries of navigation demonstrate that Earth is spherical."
            ],
            "trust_analysis": "Consistent with planetary physics, satellite telemetry, and geodetic science.",
            "sources": [
                {
                    "title": "NASA - What Is Earth?",
                    "url": "https://www.nasa.gov/audience/forstudents/5-8/features/nasa-knows/what-is-earth-58.html",
                    "domain": "nasa.gov",
                    "content": "NASA educational documentation on Earth's spherical shape, planetary radius, and satellite observations."
                }
            ]
        }
    if ("james webb" in c or "jwst" in c) and ("alien" in c or "extraterrestrial" in c):
        return {
            "verdict": "FALSE",
            "confidence": 96,
            "explanation": "NASA and the James Webb Space Telescope science team have confirmed that JWST has not discovered confirmed evidence of alien life or verified biosignatures on exoplanets.",
            "highlights": [
                "NASA mission scientists confirm no extraterrestrial life or biosignatures have been established",
                "Atmospheric observations on exoplanets like K2-18b remain tentative and under scientific debate",
                "Confirmation of extraterrestrial biological activity requires extensive, multi-year cross-validation"
            ],
            "quotes": [
                "JWST has not discovered definitive evidence of life on an exoplanet."
            ],
            "trust_analysis": "Consistent with official scientific statements from NASA Goddard and the Space Telescope Science Institute.",
            "sources": [
                {
                    "title": "NASA - James Webb Space Telescope Science Findings",
                    "url": "https://www.nasa.gov/mission/webb/",
                    "domain": "nasa.gov",
                    "content": "Official NASA mission reporting on James Webb Space Telescope exoplanet observations and scientific results."
                }
            ]
        }
    return None


def _mock_result_for_unknown(claim, sources=None):
    return {
        "verdict": "UNCERTAIN",
        "confidence": 25,
        "explanation": "There is not enough verified evidence available to determine whether this claim is true or false. Independent review of authoritative primary sources is recommended.",
        "highlights": [
            "No verified evidence was sufficient for a definitive conclusion",
            "The system does not fabricate verdicts when evidence is inadequate",
            "Review authoritative sources directly before relying on this claim"
        ],
        "quotes": [],
        "trust_analysis": "Insufficient or unverified evidence for a reliable assessment.",
        "sources": sources or [],
        "fallback": True
    }


def _cache_result(key, result):
    if len(fact_check_cache) >= _CACHE_MAX_ENTRIES:
        fact_check_cache.pop(next(iter(fact_check_cache)))
    fact_check_cache[key] = result


def fact_check(claim):
    if not isinstance(claim, str) or not claim.strip():
        return get_fallback_response(claim, "UNCERTAIN", "Invalid or empty claim.")
    claim = claim.strip()[:MAX_CLAIM_LENGTH]
    key = hashlib.sha256(claim.lower().encode()).hexdigest()
    if key in fact_check_cache:
        return fact_check_cache[key]

    try:
        # 1. Retrieve web sources if Tavily is configured
        sources = search_sources(claim) if tavily_client is not None else []

        # 2. Check for offline knowledge base matches if live search returned nothing or is unconfigured
        if not sources:
            known = _mock_knowledge_result(claim)
            if known:
                _cache_result(key, known)
                return known
            result = _mock_result_for_unknown(claim, sources=[])
            if tavily_client is not None:
                result["trust_analysis"] = "Live search retrieved no corroborated evidence for this claim."
            _cache_result(key, result)
            return result

        # 3. If Groq is not configured, we cannot perform LLM synthesis
        if groq_client is None:
            known = _mock_knowledge_result(claim)
            if known:
                _cache_result(key, known)
                return known
            result = _mock_result_for_unknown(
                claim,
                sources=sources[:8]
            )
            result["trust_analysis"] = "Live sources were retrieved, but the analysis model credentials were not configured; no verdict was guessed."
            _cache_result(key, result)
            return result

        # 4. Synthesize retrieved evidence with Groq
        context = "\n".join(
            f"SOURCE {i}: {s.get('title', 'Source')}\nURL: {s.get('url', '')}\nCONTENT: {s.get('content', '')[:800]}"
            for i, s in enumerate(sources[:8], 1)
        )
        sensitive = _claim_is_time_sensitive(claim)
        prompt = f"""You are a rigorous professional fact checker. Determine whether the CLAIM is supported, contradicted, misleading, or not established by the supplied evidence.

CLAIM: {claim}
TIME-SENSITIVE: {sensitive}

EVIDENCE:
{context}

Rules:
1. Never guess. If the evidence does not directly establish the claim, return UNCERTAIN.
2. A source merely mentioning related keywords is NOT evidence that the claim is true.
3. For current or time-sensitive claims, verify the exact office-holder, date, or event stated in the claim.
4. If sources conflict, reflect that conflict and lower confidence rather than choosing arbitrarily.
5. TRUE requires reliable evidence that directly supports the central assertion.
6. FALSE requires reliable evidence that directly contradicts the central assertion.
7. MISLEADING is for claims that contain some factual element but materially misrepresent context.
8. Do not invent facts, quotes, or citations.
9. Provide a confidence integer between 0 and 100 indicating evidence strength (e.g. 80-99 for clear corroboration, 50-75 for partial evidence, 10-40 for weak or uncertain evidence).

Return JSON only:
{{"verdict":"TRUE|FALSE|MISLEADING|UNCERTAIN","confidence":85,"explanation":"2-3 sentences","highlights":["fact 1","fact 2","fact 3"],"quotes":["short evidence snippet"],"trust_analysis":"one sentence assessing evidence quality"}}
"""
        data = None
        for model in [PRIMARY_MODEL] + FALLBACK_MODELS:
            try:
                response = groq_client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": "You are a strict evidence-grounded fact checker. You output valid JSON only. Never invent citations."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0,
                    response_format={"type": "json_object"},
                    timeout=25,
                )
                candidate = safe_json(response.choices[0].message.content)
                if isinstance(candidate, dict) and candidate.get("verdict"):
                    data = candidate
                    break
            except Exception as exc:
                logger.warning("Groq model %s failed: %s", model, exc)

        if not data:
            known = _mock_knowledge_result(claim)
            if known:
                result = known
            else:
                result = _mock_result_for_unknown(claim, sources=sources[:8])
                result["trust_analysis"] = "Live sources were retrieved, but the analysis model was unavailable; no verdict was fabricated."
        else:
            verdict = normalize_verdict(data.get("verdict"))
            try:
                confidence = int(data.get("confidence", 50))
            except (ValueError, TypeError):
                confidence = 50

            if confidence <= 0 and verdict in {"TRUE", "FALSE"}:
                confidence = 88
            elif confidence <= 0 and verdict == "MISLEADING":
                confidence = 72
            elif confidence <= 0:
                confidence = 30
            confidence = max(0, min(100, confidence))

            # Safety gate: positive/negative verdicts require relevant sources.
            relevant_count = sum(1 for s in sources if relevant_source(s.get("content", ""), claim))
            authoritative_count = sum(1 for s in sources if trusted_domain(s.get("url", "")))
            if verdict == "TRUE" and relevant_count < 2:
                verdict, confidence = "UNCERTAIN", min(confidence, 55)
            if verdict == "FALSE" and relevant_count < 1:
                verdict, confidence = "UNCERTAIN", min(confidence, 55)
            if sensitive and verdict in {"TRUE", "FALSE"} and authoritative_count == 0:
                verdict, confidence = "UNCERTAIN", min(confidence, 55)

            raw_highlights = data.get("highlights") if isinstance(data.get("highlights"), list) else []
            clean_highlights = [str(h).strip() for h in raw_highlights if str(h).strip()]

            raw_quotes = data.get("quotes") if isinstance(data.get("quotes"), list) else []
            clean_quotes = [str(q).strip() for q in raw_quotes if str(q).strip()]

            # Grounding verification for quotes: ensure quotes match retrieved source content
            grounded_quotes = []
            all_source_text = " ".join(((s.get("content") or "") + " " + (s.get("title") or "")) for s in sources).lower()
            for q in clean_quotes:
                words = re.findall(r"\w+", q.lower())
                if len(words) >= 4:
                    snippet = " ".join(words[:4])
                    if snippet in all_source_text:
                        grounded_quotes.append(q)
                elif q.lower() in all_source_text:
                    grounded_quotes.append(q)

            explanation = str(data.get("explanation") or "Insufficient evidence for a reliable conclusion.").strip()
            # If credibility safety gate downgraded verdict to UNCERTAIN, update explanation to reflect lack of authoritative evidence
            if verdict == "UNCERTAIN" and str(data.get("verdict", "")).strip().upper() in {"TRUE", "FALSE"}:
                explanation = "Available evidence from retrieved sources is insufficient or lacks required authoritative corroboration to definitively confirm or refute this claim. Review primary sources directly."

            result = {
                "verdict": verdict,
                "confidence": confidence,
                "explanation": explanation,
                "highlights": clean_highlights,
                "quotes": grounded_quotes,
                "trust_analysis": str(data.get("trust_analysis") or "Evidence quality assessed from retrieved sources.").strip(),
                "sources": sources[:8],
            }

        _cache_result(key, result)
        return result
    except Exception as exc:
        logger.exception("Fact check pipeline error: %s", exc)
        result = _mock_knowledge_result(claim) or _mock_result_for_unknown(claim)
        _cache_result(key, result)
        return result


def get_fallback_response(claim, verdict="UNCERTAIN", explanation=""):
    return {
        "verdict": normalize_verdict(verdict),
        "confidence": 50,
        "explanation": explanation or "The claim could not be reliably evaluated.",
        "highlights": [],
        "quotes": [],
        "trust_analysis": "System fallback evaluation.",
        "sources": [],
        "fallback": True
    }


def _infer_category(title, default="World"):
    lowered = title.lower()
    if any(w in lowered for w in ["tech", "ai", "chip", "cyber", "software", "data", "google", "apple", "microsoft", "robot", "crypto", "app", "meta", "nvidia"]):
        return "Technology"
    if any(w in lowered for w in ["market", "economy", "inflation", "bank", "rate", "stocks", "finance", "trade", "gdp", "dollar", "wall street", "investor", "revenue", "ceo", "business"]):
        return "Business"
    if any(w in lowered for w in ["climate", "space", "nasa", "planet", "orbit", "energy", "science", "study", "research", "physics", "health", "vaccine", "fda", "cancer", "medical", "disease", "virus"]):
        return "Science"
    return default


def get_breaking_news(category=None):
    headlines = []
    seen_titles = set()
    target_category = category.strip().capitalize() if category and isinstance(category, str) else None

    # 1. Try NewsAPI if configured
    if NEWS_API_KEY and requests is not None:
        try:
            params = {
                "language": "en",
                "pageSize": 30,
                "apiKey": NEWS_API_KEY
            }
            if target_category and target_category.lower() in {"business", "technology", "science", "health"}:
                params["category"] = target_category.lower()
            
            resp = requests.get(
                "https://newsapi.org/v2/top-headlines",
                params=params,
                headers={"User-Agent": "VerifyAI/1.0"},
                timeout=6
            )
            if resp.status_code == 200:
                for article in resp.json().get("articles", []):
                    title = (article.get("title") or "").strip()
                    url = article.get("url") or "#"
                    if title and title != "[Removed]" and title not in seen_titles:
                        seen_titles.add(title)
                        inferred_cat = target_category or _infer_category(title)
                        headlines.append({
                            "title": title,
                            "category": inferred_cat,
                            "url": url,
                            "source": article.get("source", {}).get("name", "News"),
                            "publishedAt": article.get("publishedAt", ""),
                            "image": article.get("urlToImage") or ""
                        })
                if headlines:
                    return headlines[:24]
        except Exception as exc:
            logger.warning("NewsAPI fetch failed, falling back to RSS: %s", exc)

    # 2. Balanced RSS Feed fallback
    if feedparser is not None:
        feed_items = NEWS_FEEDS.items()
        if target_category and target_category in NEWS_FEEDS:
            feed_items = [(target_category, NEWS_FEEDS[target_category])]

        for cat_name, feeds in feed_items:
            cat_count = 0
            for feed in feeds:
                if cat_count >= 5 and not target_category:
                    break
                try:
                    if requests is not None:
                        try:
                            resp = requests.get(feed, timeout=5, headers={"User-Agent": "VerifyAI/1.0"})
                            if resp.status_code != 200:
                                continue
                            parsed = feedparser.parse(resp.content)
                        except Exception:
                            continue
                    else:
                        parsed = feedparser.parse(feed)
                    for entry in parsed.entries[:6]:
                        title = getattr(entry, "title", "").strip()
                        link = getattr(entry, "link", "#")
                        if title and title not in seen_titles:
                            seen_titles.add(title)
                            cat_count += 1
                            img = ""
                            try:
                                media = getattr(entry, "media_content", None) or getattr(entry, "media_thumbnail", None) or []
                                if media and isinstance(media, list) and len(media) > 0:
                                    img = media[0].get("url", "") or ""
                            except Exception:
                                pass
                            headlines.append({
                                "title": title,
                                "category": cat_name,
                                "url": link,
                                "source": clean_domain(link) or "RSS",
                                "publishedAt": getattr(entry, "published", ""),
                                "image": img
                            })
                            if cat_count >= 5 and not target_category:
                                break
                except Exception as exc:
                    logger.debug("Feed parse error for %s: %s", feed, exc)
                    continue

    return headlines[:24]
