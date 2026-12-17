
"""
POWERGAME AI — CONVERSATION ROUTES

Handles conversation topics and long-term memory operations.
"""

from flask import Blueprint, jsonify, request

from database import (
    create_topic,
    link_chat_topic,
    get_chat,
    get_chat_topics,
    search_topics,
    get_topic_chats,
    save_memory,
    get_memories,
    search_memories,
    update_memory,
    delete_memory,
)


conversation_bp = Blueprint("conversations", __name__)


# ============================================================
# TOPIC API
# ============================================================

@conversation_bp.get("/api/topics/search")
def find_topics():

    query = request.args.get(
        "q", ""
    ).strip()

    if not query:
        return jsonify({
            "error": "Provide a topic query."
        }), 400

    return jsonify(
        search_topics(query)
    )


@conversation_bp.post("/api/topics")
def add_topic():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    try:
        topic = create_topic(
            data.get("title", ""),
            data.get("description", "")
        )

        return jsonify(topic), 201

    except Exception as error:
        return jsonify({
            "error": str(error)
        }), 400


@conversation_bp.post(
    "/api/topics/<int:topic_id>/chats/<int:chat_id>"
)
def connect_topic_chat(topic_id, chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Chat not found."
        }), 404

    try:
        link_chat_topic(
            chat_id,
            topic_id
        )

        return jsonify({
            "success": True,
            "topic_id": topic_id,
            "chat_id": chat_id
        })

    except Exception as error:
        return jsonify({
            "error": str(error)
        }), 400


@conversation_bp.get(
    "/api/chats/<int:chat_id>/topics"
)
def chat_topics(chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Chat not found."
        }), 404

    return jsonify(
        get_chat_topics(chat_id)
    )


@conversation_bp.get(
    "/api/topics/<int:topic_id>/chats"
)
def topic_chats(topic_id):

    return jsonify(
        get_topic_chats(topic_id)
    )


# ============================================================
# LONG-TERM MEMORY API
# ============================================================

@conversation_bp.get("/api/memories")
def list_memories():

    memory_type = request.args.get("type")

    return jsonify(
        get_memories(
            memory_type=memory_type
        )
    )


@conversation_bp.post("/api/memories")
def add_memory():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    try:
        memory_id = save_memory(
            content=data.get("content", ""),
            memory_type=data.get("type", "general"),
            source_chat_id=data.get("source_chat_id"),
            confidence=float(
                data.get("confidence", 1.0)
            )
        )

        return jsonify({
            "success": True,
            "memory_id": memory_id
        }), 201

    except Exception as error:
        return jsonify({
            "error": str(error)
        }), 400


@conversation_bp.get("/api/memories/search")
def find_memories():

    query = request.args.get(
        "q", ""
    ).strip()

    if not query:
        return jsonify({
            "error": "Provide a search query."
        }), 400

    return jsonify(
        search_memories(query)
    )


@conversation_bp.patch(
    "/api/memories/<int:memory_id>"
)
def edit_memory(memory_id):

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    update_memory(
        memory_id,
        content=data.get("content"),
        status=data.get("status")
    )

    return jsonify({
        "success": True
    })


@conversation_bp.delete(
    "/api/memories/<int:memory_id>"
)
def remove_memory(memory_id):

    delete_memory(memory_id)

    return jsonify({
        "success": True
    })
