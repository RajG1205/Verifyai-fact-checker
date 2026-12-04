# Copyright © 2026 Raj Gupta.
# Developed under Mech Labs.
# All rights reserved.

import os
import sys
import unittest
import json
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

# Ensure project root is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Set test environment
os.environ["RATELIMIT_STORAGE_URI"] = "memory://"
os.environ["FLASK_DEBUG"] = "false"

from app import app, sanitize_input, limiter
import logic


class VerifyAITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        cls.client = app.test_client()
        cls.orig_tavily = logic.tavily_client
        cls.orig_groq = logic.groq_client
        logic.tavily_client = None
        logic.groq_client = None

    def setUp(self):
        limiter.reset()

    @classmethod
    def tearDownClass(cls):
        logic.tavily_client = cls.orig_tavily
        logic.groq_client = cls.orig_groq

    def test_01_health_check(self):
        """Verify /health endpoint returns 200 and valid JSON status."""
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get("status"), "ok")
        self.assertEqual(data.get("service"), "VerifyAI")

    def test_02_homepage(self):
        """Verify / endpoint returns 200 and renders VerifyAI homepage."""
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        text = res.get_data(as_text=True)
        self.assertIn("VerifyAI", text)
        self.assertIn("Check Claims", text)
        self.assertIn("Review Evidence", text)
        self.assertIn("claimInput", text)

    def test_03_privacy_and_terms_pages(self):
        """Verify legal pages render with 200 and expected titles."""
        privacy_res = self.client.get("/privacy")
        self.assertEqual(privacy_res.status_code, 200)
        self.assertIn("Privacy Policy", privacy_res.get_data(as_text=True))

        terms_res = self.client.get("/terms")
        self.assertEqual(terms_res.status_code, 200)
        self.assertIn("Terms of Use", terms_res.get_data(as_text=True))

    def test_04_custom_404_page(self):
        """Verify nonexistent route returns 404 with custom error page."""
        res = self.client.get("/route-that-does-not-exist")
        self.assertEqual(res.status_code, 404)
        self.assertIn("Page not found", res.get_data(as_text=True))

    def test_05_security_headers(self):
        """Verify mandatory security headers are set on responses."""
        res = self.client.get("/")
        headers = res.headers
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("camera=()", headers.get("Permissions-Policy", ""))
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))

    def test_06_chat_method_restrictions(self):
        """Verify /chat rejects GET, PUT, DELETE with 405 Method Not Allowed."""
        get_res = self.client.get("/chat")
        self.assertEqual(get_res.status_code, 405)
        put_res = self.client.put("/chat")
        self.assertEqual(put_res.status_code, 405)

    def test_07_chat_input_validation(self):
        """Verify /chat handles empty, short, non-dict, and malformed inputs with 400 Bad Request."""
        # Empty JSON
        res1 = self.client.post("/chat", json={})
        self.assertEqual(res1.status_code, 400)
        self.assertIn("Enter a claim", res1.get_json().get("error", ""))

        # Blank string
        res2 = self.client.post("/chat", json={"message": "   "})
        self.assertEqual(res2.status_code, 400)

        # Too short (<8 chars)
        res3 = self.client.post("/chat", json={"message": "short"})
        self.assertEqual(res3.status_code, 400)
        self.assertIn("complete claim", res3.get_json().get("error", ""))

        # Non-dict JSON payload (list instead of object)
        res4 = self.client.post("/chat", json=["not", "a", "dict"])
        self.assertEqual(res4.status_code, 400)
        self.assertIn("Invalid request format", res4.get_json().get("error", ""))

    def test_08_input_sanitization(self):
        """Verify XSS and HTML tags are stripped safely."""
        dirty = "<script>alert('xss')</script><b>Did NASA fake the moon landing?</b>"
        cleaned = sanitize_input(dirty)
        self.assertNotIn("<script>", cleaned)
        self.assertNotIn("<b>", cleaned)
        self.assertIn("Did NASA fake the moon landing?", cleaned)

    def test_09_mock_fact_check_known_claims(self):
        """Verify known claims return verified results with citations."""
        moon = logic.fact_check("Did NASA fake the moon landing?")
        self.assertEqual(moon["verdict"], "FALSE")
        self.assertGreaterEqual(moon["confidence"], 80)
        self.assertGreater(len(moon["sources"]), 0)

        vaccine = logic.fact_check("Do vaccines cause autism?")
        self.assertEqual(vaccine["verdict"], "FALSE")
        self.assertGreaterEqual(vaccine["confidence"], 80)
        self.assertGreater(len(vaccine["sources"]), 0)

        covid5g = logic.fact_check("5G mobile networks cause COVID-19")
        self.assertEqual(covid5g["verdict"], "FALSE")

        flat_earth = logic.fact_check("The Earth is flat")
        self.assertEqual(flat_earth["verdict"], "FALSE")

    def test_10_unknown_claim_returns_uncertain(self):
        """Verify unverified claims return UNCERTAIN rather than hallucinating."""
        res = logic.fact_check("An arbitrary unknown unverified random assertion xyz 1234567")
        self.assertEqual(res["verdict"], "UNCERTAIN")
        self.assertLessEqual(res["confidence"], 60)
        expl = res["explanation"].lower()
        self.assertTrue(any(term in expl for term in ["not enough", "no evidence", "insufficient", "unverified", "no verified"]))

    def test_11_verdict_normalization(self):
        """Verify verdict strings are normalized into allowed values."""
        self.assertEqual(logic.normalize_verdict("true"), "TRUE")
        self.assertEqual(logic.normalize_verdict("False claim"), "FALSE")
        self.assertEqual(logic.normalize_verdict("misleading"), "MISLEADING")
        self.assertEqual(logic.normalize_verdict("unknown"), "UNCERTAIN")
        self.assertEqual(logic.normalize_verdict(None), "UNCERTAIN")

    def test_12_breaking_news_endpoint(self):
        """Verify /breaking-news returns list of news objects with categories."""
        res = self.client.get("/breaking-news")
        self.assertEqual(res.status_code, 200)
        news = res.get_json()
        self.assertIsInstance(news, list)
        if len(news) > 0:
            first = news[0]
            self.assertIn("title", first)
            self.assertIn("category", first)
            self.assertIn("url", first)
            self.assertIn("source", first)

    def test_13_branding_and_icon_assets_validity(self):
        """Verify branding and favicon static assets exist and are valid."""
        logo_png = os.path.join("static", "verifyai-logo.png")
        favicon_png = os.path.join("static", "favicon.png")
        favicon_ico = os.path.join("static", "favicon.ico")
        fav_32 = os.path.join("static", "favicon-32.png")
        fav_16 = os.path.join("static", "favicon-16.png")
        fav_svg = os.path.join("static", "favicon.svg")
        logo_svg = os.path.join("static", "verifyai-logo.svg")
        apple_icon = os.path.join("static", "apple-touch-icon.png")

        self.assertTrue(os.path.exists(logo_png), "verifyai-logo.png must exist")
        self.assertTrue(os.path.exists(logo_svg), "verifyai-logo.svg must exist")
        self.assertTrue(os.path.exists(favicon_png), "favicon.png must exist")
        self.assertTrue(os.path.exists(favicon_ico), "favicon.ico must exist")
        self.assertTrue(os.path.exists(fav_32), "favicon-32.png must exist")
        self.assertTrue(os.path.exists(fav_16), "favicon-16.png must exist")
        self.assertTrue(os.path.exists(fav_svg), "favicon.svg must exist")
        self.assertTrue(os.path.exists(apple_icon), "apple-touch-icon.png must exist")

        from PIL import Image
        with Image.open(logo_png) as img:
            self.assertEqual(img.mode, "RGBA", "verifyai-logo.png must be transparent RGBA")
            self.assertGreater(img.width, 100)
            self.assertGreater(img.height, 100)
        with Image.open(apple_icon) as img:
            self.assertEqual(img.mode, "RGBA", "apple-touch-icon.png must be transparent RGBA without background container")

    def test_14_no_duplicate_ids_in_html(self):
        """Verify index.html has no duplicate element IDs."""
        with open(os.path.join("templates", "index.html"), "r", encoding="utf-8") as f:
            content = f.read()
        import re
        ids = re.findall(r'id=["\']([^"\']+)["\']', content)
        duplicates = [x for x in ids if ids.count(x) > 1]
        self.assertEqual(set(duplicates), set(), f"Duplicate IDs found in index.html: {set(duplicates)}")

    def test_15_safe_json_parsing(self):
        """Verify safe_json handles raw JSON, markdown-wrapped JSON, and malformed strings."""
        # Clean JSON
        raw = '{"verdict": "TRUE", "confidence": 95}'
        self.assertEqual(logic.safe_json(raw), {"verdict": "TRUE", "confidence": 95})

        # Wrapped inside commentary or markdown fences
        wrapped = 'Here is the analysis:\n```json\n{"verdict": "FALSE", "confidence": 90}\n```'
        self.assertEqual(logic.safe_json(wrapped), {"verdict": "FALSE", "confidence": 90})

        # Malformed
        self.assertIsNone(logic.safe_json("Not a json at all"))
        self.assertIsNone(logic.safe_json(None))

    def test_16_clean_domain_and_trusted_domains(self):
        """Verify clean_domain and trusted_domain helper functions."""
        self.assertEqual(logic.clean_domain("https://www.reuters.com/world/article"), "reuters.com")
        self.assertEqual(logic.clean_domain("https://nasa.gov/mission"), "nasa.gov")
        self.assertEqual(logic.clean_domain("bbc.com/news"), "bbc.com")
        self.assertEqual(logic.clean_domain(""), "")
        self.assertTrue(logic.trusted_domain("https://www.reuters.com/news"))
        self.assertTrue(logic.trusted_domain("https://space.nasa.gov/data"))
        self.assertTrue(logic.trusted_domain("https://health.harvard.edu/report"))
        self.assertFalse(logic.trusted_domain("https://random-unverified-blog.xyz/post"))

    def test_17_mock_live_pipeline_workflow(self):
        """Verify the full pipeline when Tavily and Groq clients are mocked."""
        from unittest.mock import MagicMock

        mock_tavily = MagicMock()
        mock_tavily.search.return_value = {
            "results": [
                {
                    "title": "Reuters Fact Check - Official Report",
                    "url": "https://www.reuters.com/fact-check/report-123",
                    "content": "Official statistics confirm that the project was completed on schedule as reported."
                },
                {
                    "title": "BBC News - Project Overview",
                    "url": "https://www.bbc.com/news/article-456",
                    "content": "Independent audit corroborates that the project was completed as stated."
                }
            ]
        }

        mock_groq = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = json.dumps({
            "verdict": "TRUE",
            "confidence": 92,
            "explanation": "Multiple authoritative news agencies confirm that the project was completed on schedule.",
            "highlights": ["Reuters verified project completion", "BBC confirmed independent audit"],
            "quotes": ["Official statistics confirm that the project was completed on schedule"],
            "trust_analysis": "Supported by Reuters and BBC reporting."
        })
        mock_groq.chat.completions.create.return_value = MagicMock(choices=[mock_choice])

        orig_tavily = logic.tavily_client
        orig_groq = logic.groq_client
        try:
            logic.tavily_client = mock_tavily
            logic.groq_client = mock_groq

            result = logic.fact_check("The new infrastructure project was completed on schedule.")
            self.assertEqual(result["verdict"], "TRUE")
            self.assertEqual(result["confidence"], 92)
            self.assertEqual(len(result["sources"]), 2)
            self.assertEqual(result["sources"][0]["domain"], "reuters.com")
            self.assertIn("Reuters", result["trust_analysis"])
            self.assertIn("authoritative", result["explanation"])
        finally:
            logic.tavily_client = orig_tavily
            logic.groq_client = orig_groq

    def test_18_rate_limiting_enforcement(self):
        """Verify rate limiter blocks requests exceeding the configured limit."""
        # The /chat route has a limit of 3 per day.
        # Send requests until rate-limited.
        got_429 = False
        for _ in range(8):
            res = self.client.post("/chat", json={"message": "Did NASA fake the moon landing?"})
            if res.status_code == 429:
                got_429 = True
                data = res.get_json()
                self.assertIn("limit", data.get("error", "").lower())
                break
        self.assertTrue(got_429, "Expected 429 rate limit response after multiple requests")

    def test_19_developer_and_studio_identity(self):
        """Verify developer and studio branding in NOTICE, README, templates, and source headers."""
        # 1. NOTICE file
        notice_path = "NOTICE"
        self.assertTrue(os.path.exists(notice_path), "NOTICE file must exist in repository root")
        with open(notice_path, "r", encoding="utf-8") as f:
            notice_content = f.read()
        self.assertIn("Developer: Raj Gupta", notice_content)
        self.assertIn("Studio: Mech Labs", notice_content)
        self.assertIn("Copyright © 2026 Raj Gupta", notice_content)

        # 2. Homepage footer renders studio and developer identity
        home_res = self.client.get("/")
        home_text = home_res.get_data(as_text=True)
        self.assertIn("Built by", home_text)
        self.assertIn("Mech Labs", home_text)
        self.assertIn("Raj Gupta", home_text)

        # 3. README developer section
        with open("README.md", "r", encoding="utf-8") as f:
            readme_content = f.read()
        self.assertIn("### Developed by", readme_content)
        self.assertIn("**Mech Labs**", readme_content)
        self.assertIn("Created by Raj Gupta", readme_content)
        self.assertIn("© 2026 Raj Gupta. All rights reserved.", readme_content)

        # 4. Source file headers
        for src_file in ["app.py", "logic.py", os.path.join("static", "css", "site.css")]:
            with open(src_file, "r", encoding="utf-8") as f:
                head = f.read(250)
            self.assertIn("Copyright © 2026 Raj Gupta", head, f"Missing header in {src_file}")
            self.assertIn("Developed under Mech Labs", head, f"Missing header in {src_file}")

    def test_20_interactive_controls_and_element_ids(self):
        """Verify presence of interactive controls including clearBtn and copyrightYear."""
        home_res = self.client.get("/")
        home_text = home_res.get_data(as_text=True)
        self.assertIn('id="clearBtn"', home_text)
        self.assertIn('id="checkBtn"', home_text)
        self.assertIn('id="claimInput"', home_text)
        self.assertIn('id="copyrightYear"', home_text)
        self.assertIn('id="refreshNewsBtn"', home_text)
        self.assertIn('id="menuToggle"', home_text)

    def test_21_groq_production_models_configured(self):
        """Verify production Groq model list uses valid official Groq models."""
        self.assertIn("llama", logic.PRIMARY_MODEL.lower())
        self.assertTrue(all(isinstance(m, str) and len(m) > 0 for m in logic.FALLBACK_MODELS))
        # Ensure obsolete/unsupported models are not hardcoded
        self.assertNotIn("openai/gpt-oss-120b", logic.PRIMARY_MODEL)

    def test_22_claim_splitting_decimals_and_abbreviations(self):
        """Verify claim extraction preserves decimal numbers and common abbreviations."""
        # Decimal numbers shouldn't be split
        res1 = logic.extract_claims("Inflation reached 3.5% this year.")
        self.assertEqual(len(res1), 1)
        self.assertEqual(res1[0], "Inflation reached 3.5% this year.")

        # Abbreviations shouldn't break sentences
        res2 = logic.extract_claims("Dr. Smith reported that global temperatures rose by 1.2 degrees.")
        self.assertEqual(len(res2), 1)
        self.assertIn("Dr. Smith", res2[0])

        # Multiple legitimate claims
        res3 = logic.extract_claims("First claim about space exploration. Second claim about renewable energy.")
        self.assertEqual(len(res3), 2)
        self.assertEqual(res3[0], "First claim about space exploration.")
        self.assertEqual(res3[1], "Second claim about renewable energy.")

    def test_23_max_message_length_rejection(self):
        """Verify /chat rejects messages exceeding 5,000 characters with 400 Bad Request."""
        long_message = "A" * 5001
        res = self.client.post("/chat", json={"message": long_message})
        self.assertEqual(res.status_code, 400)
        data = res.get_json()
        self.assertIn("maximum allowed length", data.get("error", "").lower())

    def test_24_non_string_message_rejection(self):
        """Verify /chat rejects non-string message types with 400 Bad Request."""
        res_int = self.client.post("/chat", json={"message": 12345678})
        self.assertEqual(res_int.status_code, 400)
        self.assertIn("text string", res_int.get_json().get("error", "").lower())

        res_bool = self.client.post("/chat", json={"message": True})
        self.assertEqual(res_bool.status_code, 400)

        res_list = self.client.post("/chat", json={"message": ["claim one", "claim two"]})
        self.assertEqual(res_list.status_code, 400)

    def test_25_quote_grounding_filter(self):
        """Verify ungrounded quotes not in retrieved evidence are filtered out."""
        from unittest.mock import MagicMock
        mock_tavily = MagicMock()
        mock_tavily.search.return_value = {
            "results": [
                {
                    "title": "NASA Official Report",
                    "url": "https://www.nasa.gov/report",
                    "content": "The lunar reconnaissance orbiter successfully mapped the lunar surface in high resolution."
                },
                {
                    "title": "BBC News - Lunar Exploration",
                    "url": "https://www.bbc.com/news/lunar-orbit",
                    "content": "Independent tracking confirms the orbiter mapped the lunar surface."
                }
            ]
        }
        mock_groq = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = json.dumps({
            "verdict": "TRUE",
            "confidence": 90,
            "explanation": "NASA orbiter successfully mapped the surface.",
            "highlights": ["Orbiter mapped surface"],
            "quotes": [
                "The lunar reconnaissance orbiter successfully mapped",  # Real grounded quote
                "Completely fabricated quote that does not appear anywhere in evidence"  # Hallucinated quote
            ],
            "trust_analysis": "Supported by NASA official report."
        })
        mock_groq.chat.completions.create.return_value = MagicMock(choices=[mock_choice])

        orig_tavily = logic.tavily_client
        orig_groq = logic.groq_client
        try:
            logic.tavily_client = mock_tavily
            logic.groq_client = mock_groq

            result = logic.fact_check("Did NASA orbiter map the lunar surface?")
            self.assertEqual(result["verdict"], "TRUE")
            # Grounded quote preserved
            self.assertTrue(any("lunar reconnaissance orbiter" in q for q in result["quotes"]))
            # Hallucinated quote eliminated
            self.assertFalse(any("Completely fabricated" in q for q in result["quotes"]))
        finally:
            logic.tavily_client = orig_tavily
            logic.groq_client = orig_groq

    def test_26_empty_or_whitespace_claim_rejection(self):
        """Verify whitespace or blank claims return clear 400 error."""
        res_spaces = self.client.post("/chat", json={"message": "        "})
        self.assertEqual(res_spaces.status_code, 400)
        self.assertIn("Enter a claim", res_spaces.get_json().get("error", ""))


if __name__ == "__main__":
    unittest.main()
