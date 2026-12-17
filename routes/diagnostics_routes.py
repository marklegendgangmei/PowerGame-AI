
"""
POWERGAME AI — DIAGNOSTICS ROUTES

Provides local-only access to diagnostic status, events,
individual request traces, and diagnostic log clearing.
"""

from flask import Blueprint, jsonify, request

from diagnostics import (
    DIAGNOSTICS_ENABLED,
    get_recent_events,
    get_request_events,
    clear_diagnostics,
    get_status as get_diagnostic_status,
)


diagnostics_bp = Blueprint("diagnostics", __name__)


# ============================================================
# LOCAL ACCESS CONTROL
# ============================================================

def diagnostics_local_only():

    return request.remote_addr in (
        "127.0.0.1",
        "::1"
    )


# ============================================================
# LOCAL DIAGNOSTIC API
# ============================================================

@diagnostics_bp.get("/api/debug/diagnostics/status")
def diagnostics_status():

    if not DIAGNOSTICS_ENABLED:
        return jsonify({
            "error": "Diagnostics are disabled."
        }), 404

    if not diagnostics_local_only():
        return jsonify({
            "error": "Local access only."
        }), 403

    return jsonify(
        get_diagnostic_status()
    )


@diagnostics_bp.get("/api/debug/diagnostics/recent")
def diagnostics_recent():

    if not DIAGNOSTICS_ENABLED:
        return jsonify({
            "error": "Diagnostics are disabled."
        }), 404

    if not diagnostics_local_only():
        return jsonify({
            "error": "Local access only."
        }), 403

    try:
        limit = int(
            request.args.get("limit", 100)
        )

        events = get_recent_events(limit)

        return jsonify({
            "count": len(events),
            "events": events
        })

    except (ValueError, TypeError):
        return jsonify({
            "error": "Invalid event limit."
        }), 400


@diagnostics_bp.get(
    "/api/debug/diagnostics/request/<request_id>"
)
def diagnostics_request(request_id):

    if not DIAGNOSTICS_ENABLED:
        return jsonify({
            "error": "Diagnostics are disabled."
        }), 404

    if not diagnostics_local_only():
        return jsonify({
            "error": "Local access only."
        }), 403

    events = get_request_events(request_id)

    if not events:
        return jsonify({
            "request_id": request_id,
            "count": 0,
            "events": []
        }), 404

    return jsonify({
        "request_id": request_id,
        "count": len(events),
        "events": events
    })


@diagnostics_bp.post(
    "/api/debug/diagnostics/clear"
)
def diagnostics_clear():

    if not DIAGNOSTICS_ENABLED:
        return jsonify({
            "error": "Diagnostics are disabled."
        }), 404

    if not diagnostics_local_only():
        return jsonify({
            "error": "Local access only."
        }), 403

    if not clear_diagnostics():
        return jsonify({
            "error": "Could not clear diagnostic logs."
        }), 500

    return jsonify({
        "success": True,
        "message": "Diagnostic logs cleared."
    })
