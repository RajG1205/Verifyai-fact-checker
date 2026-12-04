<div align="center">
  <img src="static/verifyai-logo.svg" width="130" alt="VerifyAI logo" />
  <h1>VerifyAI</h1>
  <p><strong>Evidence-Assisted Automated Fact Checking System</strong></p>
  <p><em>Evidence first. Verdict second.</em></p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/Flask-3.1-000000?style=for-the-badge&logo=flask&logoColor=white" alt="Flask" />
    <img src="https://img.shields.io/badge/Groq-Inference-F55036?style=for-the-badge&logo=openai&logoColor=white" alt="Groq" />
    <img src="https://img.shields.io/badge/Tavily-Web_Search-4A90E2?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Tavily" />
    <img src="https://img.shields.io/badge/NewsAPI-Realtime_Feeds-2ECC71?style=for-the-badge&logo=rss&logoColor=white" alt="NewsAPI" />
  </p>

  <br />
  <img src="static/hero-illustration.png" width="88%" style="border-radius: 18px; box-shadow: 0 20px 50px rgba(0,0,0,0.15);" alt="VerifyAI 3D Showcase" />
  <br /><br />
</div>

---

## 1. Project Overview

**VerifyAI** is an automated, evidence-grounded fact-checking system designed to help users critically evaluate headlines, viral claims, and social media posts before sharing them. By combining real-time web retrieval via the **Tavily Search API** with structured language-model reasoning via **Groq** (utilizing `llama-3.3-70b-versatile` and `llama-3.1-8b-instant`), VerifyAI retrieves relevant citations, evaluates source credibility, and synthesizes clear, evidence-backed verdicts.

VerifyAI is built with a minimal, accessible user interface, server-side credential isolation, multi-tier rate limiting, and robust offline fallback mechanisms.

---

## 2. Problem Statement

The rapid speed at which digital information spreads across social platforms often outpaces the capacity of readers to verify claims. Misinformation, out-of-context quotes, and fabricated headlines frequently cause real-world confusion before professional fact-checkers can publish detailed investigative reports. 

Manual verification—searching through academic databases, official government gazettes, and reputable news archives—is time-consuming and friction-heavy for everyday internet users. VerifyAI addresses this challenge by streamlining source retrieval, evidence synthesis, and citation inspection into a single, intuitive workflow.

---

## 3. Objectives

- **Evidence-First Verification**: Anchor all AI evaluations strictly in retrieved web sources rather than ungrounded language model assumptions.
- **Transparent Citations**: Provide inspectable hyperlinks and publisher domains for every claim so users can verify primary evidence independently.
- **Explicit Uncertainty Reporting**: Return an `UNCERTAIN` verdict when evidence is incomplete, conflicting, or unverifiable, rather than guessing.
- **Fast, Responsive Experience**: Deliver evaluation results within seconds using high-throughput inference (Groq) and low-latency search (Tavily).
- **Accessible, Resilient Design**: Provide a responsive interface that functions across screen sizes (320px to 1440px+), supports assistive technologies, and fails safely with informative guidance when services are rate-limited or offline.

---

## 4. Features

- **Claim Extraction & Processing**: Automatically extracts and processes up to 3 distinct claims from user-submitted text or paragraphs.
- **Evidence-Assisted Verdicts**: Classifies claims into four standardized statuses:
  - `VERIFIED TRUE` (directly supported by reliable sources)
  - `FALSE CLAIM` (directly contradicted by established evidence)
  - `MISLEADING` (contains factual elements presented out of context)
  - `NEEDS VERIFICATION / UNCERTAIN` (insufficient, conflicting, or unverified evidence)
- **Confidence Estimates**: Heuristic confidence scores reflecting evidence strength, domain authority, and source agreement.
- **Key Evidence Highlights & Direct Quotes**: Bulleted key findings and relevant quotations extracted from retrieved materials.
- **Direct Source Inspection**: Expandable evidence panel listing source titles, publisher domains, and verified HTTPS links.
- **One-Click Result Copy**: Formatted clipboard copying for sharing verified findings.
- **Live News Feed & Category Filtering**: Real-time headline feed categorized by All, World, Business, Technology, and Science, with auto-refresh and manual refresh capabilities.
- **Production-Ready Security**: Input sanitization via Bleach, Content Security Policy (CSP), anti-clickjacking headers, and ProxyFix reverse-proxy handling.
- **Dual-Tier Rate Limiting**: Request limits (daily quota and burst protection) to prevent abuse and manage API costs.

---

## 5. How VerifyAI Works

```mermaid
flowchart LR
    A["👤 User Input Claim"] --> B["🛡️ Bleach Sanitization"]
    B --> C["✂️ Claim Extraction"]
    C --> D["🔍 Tavily Web Search"]
    D --> E["🧠 Groq LLM Synthesis"]
    E --> F{"⚖️ Evidence Quality Gates"}
    F -->|Corroborated| G["✅ Verdict & Citations"]
    F -->|Inconclusive| H["⚠️ Uncertain Prompt"]
```

```text
[ User Input ]
      │
      ▼
[ Input Sanitization (Bleach) ] ── (Enforces max 5,000 chars, strips tags)
      │
      ▼
[ Claim Extraction ] ── (Splits into discrete testable assertions)
      │
      ▼
[ Parallel Search (Tavily API) ] ── (Retrieves relevant web documents & official sources)
      │
      ▼
[ Evidence Synthesis (Groq API) ] ── (Zero-temperature evidence reasoning on Llama 3.3 / Llama 3.1)
      │
      ▼
[ Heuristic Quality Gates ] ── (Enforces UNCERTAIN if sources are missing, conflicting, or unverified)
      │
      ▼
[ Structured JSON Response ] ── (Verdict, confidence, explanation, highlights, citations)
      │
      ▼
[ Frontend Rendering ] ── (Card UI with badges, domain chips, and expandable source links)
```

1. **Submission & Sanitization**: The user enters a claim or headline. The Flask backend sanitizes the string using Bleach to strip unsafe markup.
2. **Claim Parsing**: `extract_claims()` partitions the message into distinct testable sentences (up to 3 per request).
3. **Evidence Retrieval**: `search_sources()` queries the Tavily API using optimized search queries (including targeted government domain filters for time-sensitive office-holder claims).
4. **LLM Evaluation**: Retrieved document snippets are assembled into a structured prompt sent to Groq. The model operates under temperature `0` and outputs strict JSON.
5. **Safety & Credibility Verification**: 
   - A positive `TRUE` verdict requires corroboration across multiple relevant sources.
   - Time-sensitive political or leadership claims require recognized authoritative sources; otherwise, the verdict defaults to `UNCERTAIN`.
6. **Result Presentation**: The frontend renders the result card with a color-coded status badge, confidence estimate, bulleted highlights, and direct source links.

---

## 6. Technology Stack

- **Backend**: Python 3.10+, Flask 3.x, Gunicorn, Werkzeug ProxyFix
- **Security & Hygiene**: Bleach (HTML sanitization), Flask-Limiter (rate limiting)
- **AI & Evidence Retrieval**:
  - [Groq Python SDK](https://console.groq.com/): High-throughput inference for `llama-3.3-70b-versatile` and `llama-3.1-8b-instant`
  - [Tavily Python SDK](https://tavily.com/): Real-time web search and evidence extraction
  - [Requests](https://requests.readthedocs.io/): HTTP client for NewsAPI integration
  - [Feedparser](https://feedparser.readthedocs.io/): Fallback RSS feed ingestion (BBC, CNBC, NYT)
- **Frontend**: Semantic HTML5, Modern CSS3 (CSS Variables, Flexbox/Grid, Responsive Media Queries, Reduced-Motion support), Vanilla JavaScript (ES6+)
- **Deployment**: Render Web Service (`render.yaml`)

---

## 7. API Integrations

| Provider | Purpose | Primary Model / Endpoint | Environment Variable | Status / Fallback |
|---|---|---|---|---|
| **Groq API** | Evidence analysis and verdict determination | `llama-3.3-70b-versatile` / `llama-3.1-8b-instant` | `GROQ_API_KEY` | Required for live AI synthesis. If absent, system defaults to verified offline knowledge base. |
| **Tavily API** | Web search and evidence document extraction | `tavily.search()` basic/advanced | `TAVILY_API_KEY` | Required for live search. If absent, system evaluates known reference claims or marks unknown claims as `UNCERTAIN`. |
| **NewsAPI** | Real-time global headlines | `https://newsapi.org/v2/top-headlines` | `NEWS_API_KEY` | Optional. When omitted or unavailable, system automatically falls back to curated BBC/CNBC RSS feeds. |

> [!NOTE]
> API keys are strictly managed on the server side via environment variables. No client-side code has access to provider credentials.

---

## 8. Environment Variables

Create a `.env` file in the project root based on `.env.example`:

| Variable | Required? | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | Recommended | `""` | API key from Groq Console for language model inference. |
| `TAVILY_API_KEY` | Recommended | `""` | API key from Tavily for real-time web evidence search. |
| `NEWS_API_KEY` | Optional | `""` | API key from NewsAPI.org for top news headlines. |
| `RATELIMIT_STORAGE_URI` | Optional | `memory://` | Storage backend for Flask-Limiter (use Redis for multi-instance deployments). |
| `STUDIO_NAME` | Optional | `Mech Labs` | Configurable studio / agency display name. |
| `DEVELOPER_NAME` | Optional | `Raj Gupta` | Configurable developer / copyright owner name. |
| `PORT` | Optional | `5000` | Port on which the application server listens. |
| `FLASK_DEBUG` | Optional | `false` | Enable or disable Flask debug mode (must remain `false` in production). |

---

## 9. Local Installation

### Prerequisites

- Python 3.10, 3.11, 3.12, or 3.13
- Git

### Installation Steps

1. **Clone the repository:**
   ```bash
   git clone https://github.com/your-username/verifyai.git
   cd VerifyAI
   ```

2. **Create and activate a virtual environment:**
   ```bash
   # Windows (PowerShell)
   python -m venv .venv
   .venv\Scripts\Activate.ps1

   # macOS / Linux
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   ```bash
   # Windows (PowerShell)
   Copy-Item .env.example .env

   # macOS / Linux
   cp .env.example .env
   ```
   Open `.env` in an editor and enter your `GROQ_API_KEY`, `TAVILY_API_KEY`, and optional `NEWS_API_KEY`.

**Run the test suite** (install the development dependencies first):
```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

---

## 10. Running the Application

### Development Mode

```bash
python app.py
```
Open your browser and navigate to `http://localhost:5000`.

### Production Mode (Gunicorn)

```bash
gunicorn --workers 1 --threads 4 --timeout 90 app:app
```

---

## 11. API Routes

| Endpoint | Method | Rate Limit | Description | Request Format | Response Format |
|---|---|---|---|---|---|
| `/` | `GET` | None | VerifyAI homepage | None | HTML |
| `/chat` | `POST` | 5/day, 12/min | Submit claim for verification | `{"message": "string"}` | `{"responses": [...], "limit": {...}}` |
| `/breaking-news`| `GET` | 30/min | Live headlines (optional `?category=`) | Query params: `category` | `[{"title": "...", "url": "...", ...}]` |
| `/health` | `GET` | Exempt | Service health check | None | `{"status": "ok", "service": "VerifyAI"}` |
| `/privacy` | `GET` | None | Privacy policy documentation | None | HTML |
| `/terms` | `GET` | None | Terms of use documentation | None | HTML |

---

## 12. Rate Limits & Request Constraints

- **Claim Length**: Maximum 5,000 characters per submission.
- **Minimum Claim Length**: Minimum 8 characters to prevent accidental submissions.
- **Extracted Claims**: Up to 3 discrete claims processed concurrently per request.
- **Request Body Cap**: 512 KB maximum payload size (`MAX_CONTENT_LENGTH`).
- **Endpoint Limits**:
  - `/chat`: 3 fact-check searches per day and 12 requests per minute per IP address.
  - `/breaking-news`: 30 requests per minute per IP address.

---

## 13. Deployment on Render

VerifyAI is configured for zero-configuration deployment on [Render](https://render.com) using the included `render.yaml` blueprint.

1. Fork or push this repository to your GitHub account.
2. Sign in to your Render Dashboard and click **New +** → **Blueprint**.
3. Select your repository. Render will automatically detect `render.yaml`.
4. In the Render Environment Variables tab, configure:
   - `GROQ_API_KEY` = your Groq API key
   - `TAVILY_API_KEY` = your Tavily API key
   - `NEWS_API_KEY` = your NewsAPI key (optional)
   - `RATELIMIT_STORAGE_URI` = `memory://` (or your Redis URL)
5. Click **Apply**. Render will run:
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn --workers 1 --threads 4 --timeout 90 app:app`
6. Verify deployment by checking `https://your-service.onrender.com/health`.

---

## 14. Project Structure

```text
VerifyAI/
├── .env.example              # Template for environment variables
├── .gitignore                # Git exclusions (caches, virtualenvs, credentials)
├── NOTICE                    # Creator attribution and licensing notice
├── README.md                 # Complete system documentation
├── render.yaml               # Render infrastructure-as-code deployment configuration
├── requirements.txt          # Runtime Python dependencies
├── requirements-dev.txt      # Runtime + test dependencies
├── app.py                    # Flask server, route controllers, rate limiting & security
├── logic.py                  # Tavily search, Groq synthesis, RSS news & offline knowledge base
├── static/
│   ├── css/
│   │   └── site.css          # Clean, responsive, accessible stylesheet
│   ├── apple-touch-icon.png  # Transparent iOS touch icon
│   ├── favicon-16.png        # Small PNG favicon
│   ├── favicon-32.png        # Standard PNG favicon
│   ├── favicon.ico           # Browser favicon fallback
│   ├── favicon.png           # High-resolution 512px PNG favicon
│   ├── site.webmanifest      # Installable app icon metadata
│   ├── favicon.svg           # Vector favicon asset
│   ├── hero-illustration.png # 3D hero showcase illustration
│   ├── verifyai-logo.png     # High-resolution primary brand logo
│   └── verifyai-logo.svg     # Vector brand logo asset
├── templates/
│   ├── index.html            # Main single-page application interface
│   ├── privacy.html          # Privacy policy page
│   ├── terms.html            # Terms of use page
│   └── 404.html              # Custom accessible 404 error page
└── tests/
    └── test_verifyai.py      # Automated test suite (26 test cases)
```

---

## 15. Limitations

- **Search Coverage**: VerifyAI's real-time accuracy depends directly on the quality, freshness, and indexing of search engine results. Obscure, local, or highly novel claims may yield insufficient evidence.
- **Paywalled & Private Data**: The system cannot access paywalled investigative articles, private databases, or confidential records.
- **Heuristic Confidence**: The confidence percentage represents a heuristic estimate based on source agreement, domain authority, and evidence consistency—it is not a calibrated Bayesian statistical probability.
- **Language Limitations**: Real-time evidence retrieval is presently optimized for English-language claims and sources.

---

## 16. Responsible Use

VerifyAI is designed as an educational and research-assistance tool to encourage evidence inspection before sharing information. It is not an infallible arbiter of truth, nor is it a substitute for professional investigative journalism, legal counsel, or medical advice. Users are encouraged to click through to primary citations and consult recognized authorities for critical health, safety, or legal matters.

---

## 17. Creator Information

VerifyAI was developed by **Raj Gupta**, a Computer Science Engineering student specializing in **Artificial Intelligence and Machine Learning** at **Ramrao Adik Institute of Technology** (RAIT).

- **Project**: VerifyAI — News Intelligence & Evidence-Led Fact Checking System
- **Focus**: Evidence retrieval, NLP factual consistency, responsible AI interfaces, and combating digital misinformation.

---

### Developed by
**Mech Labs**

Created by Raj Gupta

© 2026 Raj Gupta. All rights reserved.


## Signal Room UI refresh
The interface now foregrounds two connected workflows: live news discovery and evidence-led claim verification. The refreshed brand mark and visual system use carbon ink, acid citron, electric coral and warm paper surfaces. Existing Flask routes, news retrieval, claim verification, evidence rendering and legal pages are retained.


## Visual identity

VerifyAI uses the Tideline interface palette:
- Deep Navy `#071B2B` — primary brand and high-contrast surfaces
- Signal Teal `#167D8D` — primary actions, links and active states
- Mist Cyan `#B9E4E8` — soft highlights and contrast accents
- Cloud `#EEEEEE` — page background
- Near White `#FAFCFC` — content surfaces

The interface uses restrained borders, consistent spacing, compact controls and responsive layouts. The logo and favicon are provided as SVG assets, with raster fallbacks retained for compatibility.




## Rate limits

- Fact-check endpoint (`POST /chat`): **3 requests per day per IP address**.
- Additional burst protection: **12 requests per minute per IP address**.
- Live news endpoint: **30 requests per minute per IP address**.
- The daily allowance is counted per request/submission, not per individual sentence or extracted claim.
- Without user accounts, the server identifies a visitor by their public IP address. People sharing one network may share the same allowance.
- Local development defaults to in-memory limiter storage. For production or multiple app instances, set `RATELIMIT_STORAGE_URI` to a shared Redis URL so limits persist consistently across workers and restarts.
