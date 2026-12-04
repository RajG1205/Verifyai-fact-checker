# Copyright © 2026 Raj Gupta.
# Developed under Mech Labs.
# All rights reserved.

import os
import logging
import bleach
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix

from logic import fact_check, get_breaking_news, extract_claims

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("verifyai")

# Centralized, configurable developer & studio identity
STUDIO_NAME = os.getenv("STUDIO_NAME", "Mech Labs")
DEVELOPER_NAME = os.getenv("DEVELOPER_NAME", "Raj Gupta")
COPYRIGHT_YEAR = os.getenv("COPYRIGHT_YEAR", "2026")

app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=512 * 1024,  # 512 KB request cap
    RATELIMIT_HEADERS_ENABLED=True,
)

# Render and standard production reverse proxies forward client IP in X-Forwarded-For
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=[],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
    strategy="fixed-window",
)

MAX_MESSAGE_LENGTH = 5000
MAX_CLAIMS_PER_REQUEST = 3
executor = ThreadPoolExecutor(max_workers=3)


@app.context_processor
def inject_identity():
    return {
        "studio_name": os.getenv("STUDIO_NAME", STUDIO_NAME),
        "developer_name": os.getenv("DEVELOPER_NAME", DEVELOPER_NAME),
        "copyright_year": os.getenv("COPYRIGHT_YEAR", COPYRIGHT_YEAR),
    }


def sanitize_input(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return bleach.clean(text[:MAX_MESSAGE_LENGTH], tags=[], attributes={}, strip=True).strip()


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https:; "
        "connect-src 'self';"
    )
    if request.path == "/chat":
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers.setdefault("Cache-Control", "public, max-age=60")
    return response


@app.errorhandler(400)
def bad_request(e):
    return jsonify({"error": getattr(e, "description", "Bad request.")}), 400


@app.errorhandler(404)
def page_not_found(_):
    if request.path.startswith(("/chat", "/breaking-news", "/health")):
        return jsonify({"error": "Endpoint not found."}), 404
    return render_template("404.html"), 404


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Request is too large. Keep your claim under 5,000 characters."}), 413


@app.errorhandler(429)
def rate_limited(e):
    desc = str(getattr(e, "description", "") or "").lower()
    if "day" in desc:
        msg = "Daily limit reached. You can submit up to 3 fact-check searches per day."
        code = "DAILY_LIMIT"
    else:
        msg = "Too many requests. Please wait a moment before trying again."
        code = "RATE_LIMIT"
    return jsonify({"error": msg, "code": code}), 429


@app.errorhandler(500)
def internal_error(e):
    logger.exception("Internal server error: %s", e)
    return jsonify({"error": "An internal error occurred. Please try again later."}), 500


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/health")
@limiter.exempt
def health():
    return jsonify({"status": "ok", "service": "VerifyAI"})


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, "static"),
        "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )


@app.route("/chat", methods=["POST"])
@limiter.limit("3 per day")
@limiter.limit("12 per minute")
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"responses": [], "error": "Invalid request format. Expected a JSON object with a 'message' field."}), 400

    raw_message = data.get("message")
    if raw_message is None:
        return jsonify({"responses": [], "error": "Enter a claim to fact-check."}), 400

    if not isinstance(raw_message, str):
        return jsonify({"responses": [], "error": "Invalid request format. The 'message' field must be a text string."}), 400

    if len(raw_message.strip()) > MAX_MESSAGE_LENGTH:
        return jsonify({"responses": [], "error": f"Claim exceeds maximum allowed length of {MAX_MESSAGE_LENGTH:,} characters. Please keep it concise."}), 400

    message = sanitize_input(raw_message)

    if not message:
        return jsonify({"responses": [], "error": "Enter a claim to fact-check."}), 400

    if len(message) < 8:
        return jsonify({"responses": [], "error": "Please enter a more complete claim."}), 400

    claims = extract_claims(message)[:MAX_CLAIMS_PER_REQUEST]
    cleaned_claims = [c.strip() for c in claims if isinstance(c, str) and c.strip()]
    if not cleaned_claims:
        return jsonify({"responses": [], "error": "No verifiable claim was detected."}), 400

    responses = []
    futures = [executor.submit(fact_check, claim) for claim in cleaned_claims]

    for claim, future in zip(cleaned_claims, futures):
        try:
            result = future.result(timeout=45)
            responses.append({"claim": claim, "result": result})
        except Exception:
            logger.exception("Fact-check failed for claim: %s", claim)
            responses.append({
                "claim": claim,
                "result": {
                    "verdict": "UNCERTAIN",
                    "confidence": 50,
                    "explanation": "The evidence could not be evaluated reliably right now.",
                    "highlights": [],
                    "quotes": [],
                    "sources": [],
                    "trust_analysis": "Verification was incomplete."
                }
            })

    return jsonify({"responses": responses, "limit": {"daily": 3, "scope": "per IP address"}})


@app.route("/breaking-news")
@limiter.limit("30 per minute")
def breaking_news():
    category = request.args.get("category", "").strip().lower()
    try:
        return jsonify(get_breaking_news(category=category or None))
    except Exception:
        logger.exception("Breaking news error")
        return jsonify([])


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    debug = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    app.run(host="0.0.0.0", port=port, debug=debug)
