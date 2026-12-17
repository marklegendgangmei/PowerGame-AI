
import threading
import webbrowser

from flask import (
    Flask,
    jsonify,
    request,
    send_from_directory,
)

from werkzeug.exceptions import RequestEntityTooLarge

from config import (
    STATIC_DIR,
    HOST,
    PORT,
    DEFAULT_MODEL,
    LOCAL_TIMEZONE,
)

from database import init_db

from diagnostics import DIAGNOSTICS_ENABLED

from services.time_service import get_time_info

from routes import register_routes


# ============================================================
# FLASK APPLICATION
# ============================================================

app = Flask(
    __name__,
    static_folder=STATIC_DIR,
    static_url_path="",
)

app.config["MAX_CONTENT_LENGTH"] = 2_000_000


# ============================================================
# ROUTE REGISTRATION
# ============================================================

register_routes(app)


# ============================================================
# HEALTH
# ============================================================

@app.get("/api/health")
def health():
    time_info = get_time_info()

    return jsonify({
        "status": "running",
        "default_model": DEFAULT_MODEL,
        "current_time": time_info["local_time"],
        "local_timestamp": time_info["local_iso"],
        "utc_timestamp": time_info["utc_time"],
        "timezone": time_info["timezone"],
        "research_policy": (
            "USER_URL_FIRST_THEN_SEARXNG_ONLY"
        ),
        "knowledge_policy": (
            "RESEARCH_EVIDENCE_BY_DEFAULT_"
            "PRETRAINED_KNOWLEDGE_ONLY_WITH_EXPLICIT_AUTHORIZATION"
        ),
        "conversation_gate": {
            "enabled": True,
            "intents": [
                "CONVERSATIONAL",
                "CONTENT_TRANSFORMATION",
                "CREATIVE_GENERATION",
                "CONTEXTUAL_RESPONSE",
                "CLARIFICATION_REQUIRED",
                "FACTUAL_RESEARCH",
            ],
            "research_route": "FACTUAL_RESEARCH_ONLY",
            "failure_policy": "CLARIFICATION_REQUIRED",
        },
        "features": {
            "dynamic_model_selection": True,
            "timestamps": True,
            "chat_urls": True,
            "full_chat_retrieval": True,
            "chat_search": True,
            "topic_management": True,
            "memory_storage": True,
            "memory_retrieval": True,
            "project_management": True,
            "work_sessions": True,
            "url_extraction": True,
            "url_reading": True,
            "searxng_search": True,
            "webpage_reading": True,
            "deterministic_research_failure": True,
            "explicit_pretrained_authorization": True,
            "per_request_knowledge_mode": True,
            "conversation_gate": True,
            "diagnostics": DIAGNOSTICS_ENABLED,
        },
    })


# ============================================================
# ERROR HANDLING
# ============================================================

@app.errorhandler(RequestEntityTooLarge)
def handle_request_too_large(error):
    return jsonify({
        "error": "Request body too large.",
    }), 413


@app.errorhandler(404)
def handle_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({
            "error": "Unknown endpoint.",
        }), 404

    return error


# ============================================================
# FRONTEND
# ============================================================

@app.get("/")
def index():
    return send_from_directory(
        STATIC_DIR,
        "index.html",
    )


# ============================================================
# START SERVER
# ============================================================

if __name__ == "__main__":
    init_db()

    startup_time = get_time_info()

    print("=" * 60)
    print("POWERGAME AI — MODULAR SERVER")
    print("=" * 60)
    print(f"Address: http://{HOST}:{PORT}")
    print(f"Default model: {DEFAULT_MODEL}")
    print(f"Timezone: {LOCAL_TIMEZONE}")
    print(f"Startup time: {startup_time['local_time']}")
    print("Research: User URL reading → SearXNG only")
    print("Search provider: SearXNG")
    print("Wikipedia: Removed")
    print("DDGS: Removed")
    print("Knowledge policy: Research evidence by default")
    print(
        "Pretrained fallback: Explicit user authorization only"
    )
    print("Conversation gate: Enabled")
    print("Research routing: FACTUAL_RESEARCH only")
    print(
        "Classifier failure: Clarification required"
    )
    print(
        "Diagnostics: "
        + ("Enabled" if DIAGNOSTICS_ENABLED else "Disabled")
    )
    print("=" * 60)

    threading.Timer(
        1.0,
        lambda: webbrowser.open(
            f"http://{HOST}:{PORT}"
        ),
    ).start()

    app.run(
        host=HOST,
        port=PORT,
        debug=False,
        threaded=True,
    )
