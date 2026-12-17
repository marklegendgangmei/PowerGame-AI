
"""
POWERGAME AI — KNOWLEDGE ROUTES

Handles model discovery, webpage reading, and internet search.

Internet search uses SearXNG only.
"""

from flask import Blueprint, current_app, jsonify, request

from config import DEFAULT_MODEL

from services.ollama_service import (
    get_installed_models,
)

from services.web_research_service import (
    read_webpage_content,
    search_searxng,
)


knowledge_bp = Blueprint("knowledge", __name__)


# ============================================================
# MODEL API
# ============================================================

@knowledge_bp.get("/api/models")
def list_models():

    try:
        models = get_installed_models()

        return jsonify({
            "models": models,
            "default": (
                DEFAULT_MODEL
                if DEFAULT_MODEL in models
                else models[0] if models else None
            )
        })

    except Exception as error:
        current_app.logger.exception(
            "Model retrieval failed"
        )

        return jsonify({
            "error": str(error)
        }), 503


# ============================================================
# WEBPAGE READING API
# ============================================================

@knowledge_bp.post("/api/read")
def read_webpage():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    url = str(
        data.get("url", "")
    ).strip()

    try:
        result = read_webpage_content(url)
        return jsonify(result)

    except Exception as error:
        current_app.logger.exception(
            "Webpage reading failed"
        )

        status_code = getattr(
            error,
            "status_code",
            None
        )

        return jsonify({
            "error": str(error),
            "upstream_status_code": status_code
        }), 502


# ============================================================
# INTERNET SEARCH — SEARXNG ONLY
# ============================================================

@knowledge_bp.post("/api/search")
def internet_search():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    query = str(
        data.get("query", "")
    ).strip()

    if not query or len(query) > 1000:
        return jsonify({
            "error": "Invalid search query."
        }), 400

    try:
        max_results = max(
            1,
            min(
                int(data.get("max_results", 10)),
                20
            )
        )

    except (ValueError, TypeError):
        return jsonify({
            "error": "Invalid max_results value."
        }), 400

    try:
        results = search_searxng(
            query,
            max_results
        )

        return jsonify({
            "query": query,
            "provider": "SEARXNG",
            "count": len(results),
            "results": results
        })

    except Exception as error:

        upstream_status = getattr(
            error,
            "status_code",
            None
        )

        current_app.logger.error(
            "SearXNG search failed. HTTP status: %s. Error: %s",
            upstream_status,
            error
        )

        response = {
            "error": str(error),
            "provider": "SEARXNG",
            "upstream_status_code": upstream_status
        }

        return jsonify(response), 502
