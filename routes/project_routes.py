
"""
POWERGAME AI — PROJECT ROUTES

Handles project creation, retrieval, updates, chat linking,
activity tracking, and work-session management.
"""

from flask import Blueprint, jsonify, request

from database import (
    create_project,
    get_projects,
    get_project,
    update_project,
    link_project_chat,
    get_chat,
    get_project_chats,
    record_project_activity,
    get_project_activity,
    start_work_session,
    end_work_session,
    get_work_sessions,
    get_project_time_summary,
)


project_bp = Blueprint("projects", __name__)


# ============================================================
# PROJECT API
# ============================================================

@project_bp.get("/api/projects")
def list_projects():

    return jsonify(
        get_projects()
    )


@project_bp.post("/api/projects")
def add_project():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    try:
        project_id = create_project(
            name=data.get("name", ""),
            description=data.get("description", ""),
            estimated_remaining_minutes=data.get(
                "estimated_remaining_minutes"
            )
        )

        chat_id = data.get("chat_id")

        if chat_id is not None:
            link_project_chat(
                project_id,
                int(chat_id)
            )

        return jsonify({
            "success": True,
            "project_id": project_id,
            "project": get_project(project_id)
        }), 201

    except Exception as error:
        return jsonify({
            "error": str(error)
        }), 400


@project_bp.get("/api/projects/<int:project_id>")
def project_details(project_id):

    project = get_project(project_id)

    if not project:
        return jsonify({
            "error": "Project not found."
        }), 404

    return jsonify({
        "project": project,
        "chats": get_project_chats(project_id),
        "activity": get_project_activity(project_id),
        "sessions": get_work_sessions(project_id),
        "time": get_project_time_summary(project_id)
    })


@project_bp.patch("/api/projects/<int:project_id>")
def edit_project(project_id):

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    if not get_project(project_id):
        return jsonify({
            "error": "Project not found."
        }), 404

    update_project(
        project_id,
        name=data.get("name"),
        description=data.get("description"),
        status=data.get("status"),
        estimated_remaining_minutes=data.get(
            "estimated_remaining_minutes"
        ),
        notes=data.get("notes")
    )

    return jsonify({
        "success": True,
        "project": get_project(project_id)
    })


@project_bp.post(
    "/api/projects/<int:project_id>/chats/<int:chat_id>"
)
def connect_project_chat(project_id, chat_id):

    if not get_project(project_id):
        return jsonify({
            "error": "Project not found."
        }), 404

    if not get_chat(chat_id):
        return jsonify({
            "error": "Chat not found."
        }), 404

    link_project_chat(
        project_id,
        chat_id
    )

    return jsonify({
        "success": True
    })


@project_bp.post(
    "/api/projects/<int:project_id>/activity"
)
def add_project_activity(project_id):

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    if not get_project(project_id):
        return jsonify({
            "error": "Project not found."
        }), 404

    try:
        activity_id = record_project_activity(
            project_id,
            description=data.get("description", ""),
            activity_type=data.get("type", "note"),
            chat_id=data.get("chat_id"),
            duration_minutes=data.get(
                "duration_minutes", 0
            )
        )

        return jsonify({
            "success": True,
            "activity_id": activity_id
        }), 201

    except Exception as error:
        return jsonify({
            "error": str(error)
        }), 400


@project_bp.post(
    "/api/projects/<int:project_id>/sessions/start"
)
def begin_project_session(project_id):

    data = request.get_json(silent=True) or {}

    if not get_project(project_id):
        return jsonify({
            "error": "Project not found."
        }), 404

    session_id = start_work_session(
        project_id,
        chat_id=data.get("chat_id"),
        notes=data.get("notes", "")
    )

    return jsonify({
        "success": True,
        "session_id": session_id
    })


@project_bp.post(
    "/api/projects/<int:project_id>/sessions/stop"
)
def stop_project_session(project_id):

    if not get_project(project_id):
        return jsonify({
            "error": "Project not found."
        }), 404

    sessions = get_work_sessions(project_id)

    active = next(
        (
            session
            for session in reversed(sessions)
            if session["ended_at"] is None
        ),
        None
    )

    if not active:
        return jsonify({
            "error": "No active work session."
        }), 404

    end_work_session(
        active["id"]
    )

    return jsonify({
        "success": True,
        "time": get_project_time_summary(project_id)
    })
