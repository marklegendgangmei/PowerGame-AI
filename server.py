
import threading
import time
import urllib.error
import webbrowser

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from config import (
    STATIC_DIR,
    HOST,
    PORT,
    DEFAULT_MODEL,
    LOCAL_TIMEZONE
)

from database import (
    init_db,
    create_chat,
    get_chats,
    get_chat,
    get_messages,
    get_full_chat,
    save_message,
    update_chat_title,
    delete_chat,
    search_chats,
    create_topic,
    link_chat_topic,
    get_chat_topics,
    search_topics,
    get_topic_chats,
    save_memory,
    get_memories,
    search_memories,
    update_memory,
    delete_memory,
    create_project,
    get_projects,
    get_project,
    update_project,
    link_project_chat,
    get_project_chats,
    record_project_activity,
    get_project_activity,
    start_work_session,
    end_work_session,
    get_work_sessions,
    get_project_time_summary
)

from diagnostics import (
    DIAGNOSTICS_ENABLED,
    new_request_id,
    get_recent_events,
    get_request_events,
    clear_diagnostics,
    get_status as get_diagnostic_status
)

from services.time_service import (
    get_time_info,
    current_time,
    utc_time
)

from services.ollama_service import (
    safe_diagnostic,
    get_installed_models,
    ask_ollama
)

from services.web_research_service import (
    read_webpage_content,
    search_searxng
)

from services.research_service import research


# ============================================================
# FLASK APPLICATION
# ============================================================

app = Flask(
    __name__,
    static_folder=STATIC_DIR,
    static_url_path=""
)

app.config["MAX_CONTENT_LENGTH"] = 2_000_000


# ============================================================
# DIAGNOSTIC HELPERS
# ============================================================

def log_diagnostic_error(request_id, stage, error):

    safe_diagnostic(
        request_id,
        "request_error",
        {
            "stage": stage,
            "error_type": type(error).__name__,
            "error": str(error)
        }
    )


def diagnostics_local_only():

    return request.remote_addr in (
        "127.0.0.1",
        "::1"
    )


# ============================================================
# REQUEST MODE RECOGNITION
# ============================================================

def explicitly_authorizes_pretrained_knowledge(message):
    """
    Detect explicit permission to use the model's pretrained knowledge.

    This decision is made independently for each request.
    It is never stored as a permanent conversation setting.
    """

    text = str(message or "").strip().lower()

    if not text:
        return False

    negative_phrases = (
        "do not use pretrained knowledge",
        "don't use pretrained knowledge",
        "never use pretrained knowledge",
        "do not use your own knowledge",
        "don't use your own knowledge",
        "do not guess from your knowledge",
        "don't guess from your knowledge"
    )

    if any(phrase in text for phrase in negative_phrases):
        return False

    authorization_phrases = (
        "use your pretrained knowledge",
        "use pretrained knowledge",
        "answer from pretrained knowledge",
        "answer using pretrained knowledge",
        "use your own knowledge",
        "answer from your own knowledge",
        "answer using your own knowledge",
        "use what you know",
        "answer from what you know",
        "answer using what you know",
        "you can use pretrained knowledge",
        "i authorize pretrained knowledge",
        "use your internal knowledge",
        "answer from your internal knowledge"
    )

    return any(
        phrase in text
        for phrase in authorization_phrases
    )


def explicitly_requests_no_research(message):
    """
    Detect an explicit instruction to skip research.

    This only takes effect when pretrained knowledge has also
    been explicitly authorized.
    """

    text = str(message or "").strip().lower()

    phrases = (
        "do not research",
        "don't research",
        "do not search",
        "don't search",
        "without researching",
        "without research",
        "without searching",
        "no need to research",
        "no need to search"
    )

    return any(
        phrase in text
        for phrase in phrases
    )


def explicitly_requests_research_again(message):
    """
    A fresh research instruction takes priority over an earlier
    or simultaneous pretrained-knowledge authorization.
    """

    text = str(message or "").strip().lower()

    phrases = (
        "research again",
        "research this again",
        "research it again",
        "search again",
        "look it up",
        "look this up",
        "look it up online",
        "search the web",
        "research this",
        "do fresh research",
        "verify online",
        "verify this online",
        "check online",
        "find sources",
        "use sources",
        "research using sources",
        "check current sources"
    )

    return any(
        phrase in text
        for phrase in phrases
    )


# ============================================================
# RESEARCH FAILURE HANDLING
# ============================================================

def normalize_research_result(result):

    if not isinstance(result, dict):
        return {
            "status": "SEARCH FAILED",
            "evidence": "",
            "source": "",
            "title": "",
            "method": "",
            "reason": (
                "The research service returned an invalid result."
            ),
            "status_code": None,
            "errors": []
        }

    normalized = dict(result)

    normalized["status"] = str(
        normalized.get("status") or "SEARCH FAILED"
    ).strip().upper()

    normalized["evidence"] = str(
        normalized.get("evidence") or ""
    ).strip()

    normalized["source"] = str(
        normalized.get("source") or ""
    ).strip()

    normalized["title"] = str(
        normalized.get("title") or ""
    ).strip()

    normalized["method"] = str(
        normalized.get("method") or ""
    ).strip()

    normalized["reason"] = str(
        normalized.get("reason") or ""
    ).strip()

    normalized["errors"] = (
        normalized.get("errors")
        if isinstance(normalized.get("errors"), list)
        else []
    )

    status_code = normalized.get(
        "status_code",
        normalized.get("upstream_status_code")
    )

    try:
        normalized["status_code"] = (
            int(status_code)
            if status_code is not None
            else None
        )
    except (ValueError, TypeError):
        normalized["status_code"] = None

    return normalized


def get_research_failure_reason(result):

    reason = result.get("reason")

    if reason:
        return reason

    status_code = result.get("status_code")

    if status_code == 404:
        return (
            "SearXNG returned HTTP 404. The search endpoint "
            "could not be found. The research process stopped "
            "without switching to another provider."
        )

    status = result.get("status", "UNKNOWN")

    known_reasons = {
        "READ FAILED": (
            "The supplied webpage could not be retrieved or read."
        ),
        "SEARCH FAILED": (
            "SearXNG could not complete the search."
        ),
        "NO ADEQUATE EVIDENCE": (
            "SearXNG returned search results, but the retrieved "
            "material did not contain adequate evidence to answer "
            "the question."
        ),
        "INVALID RESULT": (
            "The research service returned an invalid result."
        )
    }

    return known_reasons.get(
        status,
        "Research did not produce adequate evidence."
    )


def build_research_failure_answer(result):

    status = result.get(
        "status",
        "UNKNOWN"
    )

    reason = get_research_failure_reason(result)

    errors = result.get("errors")

    details = ""

    if isinstance(errors, list) and errors:
        readable_errors = [
            str(item).strip()
            for item in errors
            if str(item).strip()
        ]

        if readable_errors:
            details = (
                "\n\nTechnical details:\n"
                + "\n".join(
                    f"- {item}"
                    for item in readable_errors[:4]
                )
            )

    status_code = result.get("status_code")

    if status_code is not None:
        details += (
            f"\n\nHTTP status code: {status_code}"
        )

    return (
        "I cannot provide a reliable answer because research "
        "did not produce adequate evidence.\n\n"
        f"Research status: {status}\n\n"
        f"Reason: {reason}\n\n"
        "Evidence status: No adequate evidence was retrieved "
        "to support an answer.\n\n"
        "I will not guess or silently substitute information "
        "from my pretrained knowledge.\n\n"
        "If you explicitly authorize it, I can answer using "
        "pretrained knowledge and clearly label that answer."
        f"{details}"
    )


# ============================================================
# OLLAMA MODEL SELECTION
# ============================================================

def select_model(data):

    installed_models = get_installed_models()

    if not installed_models:
        raise RuntimeError(
            "No Ollama models are installed."
        )

    selected_model = str(
        data.get("model") or DEFAULT_MODEL
    ).strip()

    if selected_model not in installed_models:
        raise ValueError(
            "Selected model is not installed. "
            f"Available models: {', '.join(installed_models)}"
        )

    return selected_model, installed_models


# ============================================================
# MODEL PROMPT CONSTRUCTION
# ============================================================

def build_research_prompt(time_info, research_result):

    return f"""
You are POWERGAME AI.

CURRENT DATE AND TIME:
Local time: {time_info['local_time']}
Local ISO timestamp: {time_info['local_iso']}
UTC timestamp: {time_info['utc_time']}
Timezone: {time_info['timezone']}

RESEARCH MODE: EVIDENCE REQUIRED

The user has not authorized a fallback to pretrained knowledge.

Answer the latest user request using ONLY the retrieved evidence
provided below.

RULES:

1. Do not use pretrained knowledge to fill gaps in the evidence.
2. Do not invent facts, names, dates, quotations, events or statistics.
3. Do not treat search-result snippets as verified evidence.
4. Do not claim a source supports something it does not state.
5. Do not invent or modify source URLs.
6. Cite the source URL when using its information.
7. If the evidence does not answer the question, say that the
   retrieved evidence is insufficient.
8. Do not use previous assistant answers as factual evidence.
9. Distinguish what the source explicitly states from any
   interpretation you make.
10. Never pretend that a research failure was successful.

RESEARCH STATUS:
{research_result['status']}

EVIDENCE:
{research_result['evidence']}

SOURCE:
{research_result['source']}

SOURCE TITLE:
{research_result['title']}
"""


def build_pretrained_prompt(time_info, research_result):

    return f"""
You are POWERGAME AI.

CURRENT DATE AND TIME:
Local time: {time_info['local_time']}
Local ISO timestamp: {time_info['local_iso']}
UTC timestamp: {time_info['utc_time']}
Timezone: {time_info['timezone']}

RESEARCH MODE: PRETRAINED KNOWLEDGE AUTHORIZED

The user has explicitly authorized the use of pretrained knowledge
for this request.

You may answer from your pretrained knowledge.

MANDATORY RULES:

1. Begin your answer with:
   "Pretrained knowledge (not verified by live research):"

2. Do not claim that the answer was verified by live research.
3. Do not invent citations, URLs, sources or quotations.
4. Clearly state uncertainty when appropriate.
5. Do not present potentially outdated information as current.
6. Do not pretend that failed research succeeded.
7. Do not describe unavailable research evidence as verified fact.

Research status:
{research_result['status']}

Research failure reason:
{get_research_failure_reason(research_result)}

The user has authorized pretrained knowledge.
Answer the latest user request accordingly.
"""


def build_normal_prompt(time_info):

    return f"""
You are POWERGAME AI.

CURRENT DATE AND TIME:
Local time: {time_info['local_time']}
Local ISO timestamp: {time_info['local_iso']}
UTC timestamp: {time_info['utc_time']}
Timezone: {time_info['timezone']}

The user has requested a text-processing or other task that
does not require factual web research.

Follow the user's instructions directly.

Do not invent information that is not present in user-provided
material when performing summarization, rewriting, translation,
or other text-processing tasks.
"""


# ============================================================
# MODEL MESSAGE CONSTRUCTION
# ============================================================

def build_model_messages(system_prompt, history):

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    messages.extend([
        {
            "role": item["role"],
            "content": item["content"]
        }
        for item in history[-40:]
        if item.get("role") in ("user", "assistant")
    ])

    return messages


# ============================================================
# MODEL API
# ============================================================

@app.get("/api/models")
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
        app.logger.exception(
            "Model retrieval failed"
        )

        return jsonify({
            "error": str(error)
        }), 503


# ============================================================
# WEBPAGE READING API
# ============================================================

@app.post("/api/read")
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
        app.logger.exception(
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

@app.post("/api/search")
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

        app.logger.error(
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


# ============================================================
# CHAT URL AND CONVERSATION RETRIEVAL
# ============================================================

def chat_url(chat_id):

    return f"http://{HOST}:{PORT}/chat/{chat_id}"


@app.get("/chat/<int:chat_id>")
def open_chat_url(chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Conversation not found."
        }), 404

    return send_from_directory(
        STATIC_DIR,
        "index.html"
    )


@app.get("/api/chats/<int:chat_id>")
def retrieve_full_chat(chat_id):

    result = get_full_chat(chat_id)

    if not result:
        return jsonify({
            "error": "Conversation not found."
        }), 404

    result["url"] = chat_url(chat_id)

    return jsonify(result)


@app.get("/api/chats/<int:chat_id>/messages")
def chat_messages(chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Conversation not found."
        }), 404

    return jsonify(
        get_messages(chat_id)
    )


@app.get("/api/chats/search")
def find_chats():

    query = request.args.get(
        "q", ""
    ).strip()

    if not query:
        return jsonify({
            "error": "Provide a search query."
        }), 400

    try:
        results = search_chats(query)

        for item in results:
            item["url"] = chat_url(item["id"])

        return jsonify({
            "query": query,
            "count": len(results),
            "results": results
        })

    except Exception as error:
        app.logger.exception(
            "Chat search failed"
        )

        return jsonify({
            "error": str(error)
        }), 500


# ============================================================
# TOPIC API
# ============================================================

@app.get("/api/topics/search")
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


@app.post("/api/topics")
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


@app.post("/api/topics/<int:topic_id>/chats/<int:chat_id>")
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


@app.get("/api/chats/<int:chat_id>/topics")
def chat_topics(chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Chat not found."
        }), 404

    return jsonify(
        get_chat_topics(chat_id)
    )


@app.get("/api/topics/<int:topic_id>/chats")
def topic_chats(topic_id):

    return jsonify(
        get_topic_chats(topic_id)
    )


# ============================================================
# LONG-TERM MEMORY API
# ============================================================

@app.get("/api/memories")
def list_memories():

    memory_type = request.args.get("type")

    return jsonify(
        get_memories(
            memory_type=memory_type
        )
    )


@app.post("/api/memories")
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


@app.get("/api/memories/search")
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


@app.patch("/api/memories/<int:memory_id>")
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


@app.delete("/api/memories/<int:memory_id>")
def remove_memory(memory_id):

    delete_memory(memory_id)

    return jsonify({
        "success": True
    })


# ============================================================
# PROJECT API
# ============================================================

@app.get("/api/projects")
def list_projects():

    return jsonify(
        get_projects()
    )


@app.post("/api/projects")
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


@app.get("/api/projects/<int:project_id>")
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


@app.patch("/api/projects/<int:project_id>")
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


@app.post("/api/projects/<int:project_id>/chats/<int:chat_id>")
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


@app.post("/api/projects/<int:project_id>/activity")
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


@app.post("/api/projects/<int:project_id>/sessions/start")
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


@app.post("/api/projects/<int:project_id>/sessions/stop")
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


# ============================================================
# CHAT CREATION AND MANAGEMENT
# ============================================================

@app.get("/api/chats")
def list_chats():

    chats = get_chats()

    for item in chats:
        item["url"] = chat_url(item["id"])

    return jsonify(chats)


@app.post("/api/chats")
def new_chat():

    chat_id = create_chat()

    return jsonify({
        "id": chat_id,
        "url": chat_url(chat_id)
    }), 201


@app.delete("/api/chats/<int:chat_id>")
def remove_chat(chat_id):

    if not get_chat(chat_id):
        return jsonify({
            "error": "Conversation not found."
        }), 404

    delete_chat(chat_id)

    return jsonify({
        "success": True
    })


# ============================================================
# AI CHAT
# ============================================================

@app.post("/api/chat")
def chat():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON request."
        }), 400

    request_id = new_request_id()
    request_started_at = time.perf_counter()
    current_stage = "request_start"

    safe_diagnostic(
        request_id,
        "request_start",
        {
            "method": request.method,
            "path": request.path,
            "timestamp": utc_time()
        }
    )

    try:

        time_info = get_time_info()

        chat_id = int(
            data.get("chat_id", 0)
        )

        user_message = str(
            data.get("message", "")
        ).strip()

        if not user_message:
            return jsonify({
                "error": "Message cannot be empty."
            }), 400

        if len(user_message) > 50000:
            return jsonify({
                "error": "Message is too long."
            }), 400

        safe_diagnostic(
            request_id,
            "request_input",
            {
                "chat_id": chat_id,
                "message_characters": len(user_message)
            }
        )

        # ----------------------------------------------------
        # CONVERSATION RETRIEVAL
        # ----------------------------------------------------

        current_stage = "conversation_retrieval"

        conversation = get_chat(chat_id)

        if not conversation:
            return jsonify({
                "error": "Conversation not found."
            }), 404

        # ----------------------------------------------------
        # SAVE USER MESSAGE
        # ----------------------------------------------------

        current_stage = "save_user_message"

        save_message(
            chat_id,
            "user",
            user_message
        )

        history = get_messages(chat_id)

        if len(history) == 1:
            title = user_message.replace(
                "\n", " "
            )[:65]

            update_chat_title(
                chat_id,
                title
            )

        # ----------------------------------------------------
        # REQUEST AUTHORIZATION
        # ----------------------------------------------------

        current_stage = "request_mode"

        pretrained_authorized = (
            explicitly_authorizes_pretrained_knowledge(
                user_message
            )
        )

        research_again = (
            explicitly_requests_research_again(
                user_message
            )
        )

        skip_research = (
            pretrained_authorized
            and explicitly_requests_no_research(
                user_message
            )
            and not research_again
        )

        safe_diagnostic(
            request_id,
            "request_mode",
            {
                "pretrained_authorized": pretrained_authorized,
                "research_again": research_again,
                "skip_research": skip_research
            }
        )

        # ----------------------------------------------------
        # RESEARCH
        # ----------------------------------------------------

        research_result = {
            "status": "NOT REQUIRED",
            "evidence": "",
            "source": "",
            "title": "",
            "method": "",
            "reason": "",
            "status_code": None,
            "errors": []
        }

        if not skip_research:

            current_stage = "research"

            safe_diagnostic(
                request_id,
                "research_start",
                {
                    "policy": (
                        "USER_URL_FIRST_THEN_SEARXNG_ONLY"
                    )
                }
            )

            try:
                research_result = normalize_research_result(
                    research(
                        user_message,
                        request_id=request_id
                    )
                )

            except Exception as error:

                app.logger.exception(
                    "Research pipeline failed"
                )

                research_result = {
                    "status": "SEARCH FAILED",
                    "evidence": "",
                    "source": "",
                    "title": "",
                    "method": "",
                    "reason": (
                        "The research pipeline encountered an "
                        "unexpected error: "
                        f"{type(error).__name__}: {error}"
                    ),
                    "status_code": getattr(
                        error,
                        "status_code",
                        None
                    ),
                    "errors": [str(error)]
                }

            safe_diagnostic(
                request_id,
                "research_complete",
                {
                    "status": research_result["status"],
                    "source": research_result["source"],
                    "method": research_result["method"],
                    "status_code": research_result["status_code"],
                    "evidence_characters": len(
                        research_result["evidence"]
                    )
                }
            )

        # ----------------------------------------------------
        # VALIDATE RESEARCH RESULT
        # ----------------------------------------------------

        research_status = research_result["status"]

        if (
            research_status == "SUCCESS"
            and not research_result["evidence"]
        ):
            research_result["status"] = (
                "NO ADEQUATE EVIDENCE"
            )

            research_result["reason"] = (
                "The research service reported success but returned "
                "no usable evidence."
            )

            research_status = (
                "NO ADEQUATE EVIDENCE"
            )

        # ----------------------------------------------------
        # CRITICAL ENFORCEMENT
        #
        # Research failed + no explicit authorization:
        # Do not call Ollama.
        # Generate the failure response in Python.
        # ----------------------------------------------------

        deterministic_failure = (
            research_status not in (
                "SUCCESS",
                "NOT REQUIRED"
            )
            and not pretrained_authorized
        )

        if deterministic_failure:

            current_stage = "deterministic_research_failure"

            answer = build_research_failure_answer(
                research_result
            )

            save_message(
                chat_id,
                "assistant",
                answer
            )

            duration = round(
                time.perf_counter() - request_started_at,
                3
            )

            safe_diagnostic(
                request_id,
                "request_complete",
                {
                    "status": "RESEARCH_FAILED",
                    "ollama_called": False,
                    "research_status": research_result["status"],
                    "research_method": research_result["method"],
                    "research_status_code": research_result["status_code"],
                    "duration_seconds": duration
                }
            )

            return jsonify({
                "chat_id": chat_id,
                "chat_url": chat_url(chat_id),
                "request_id": request_id,
                "answer": answer,
                "model": None,
                "title": get_chat(chat_id)["title"],
                "timestamp": time_info["utc_time"],
                "local_time": time_info["local_time"],
                "local_timestamp": time_info["local_iso"],
                "timezone": time_info["timezone"],
                "research_status": research_result["status"],
                "research_source": research_result["source"],
                "research_title": research_result["title"],
                "research_method": research_result["method"],
                "research_reason": get_research_failure_reason(
                    research_result
                ),
                "research_status_code": research_result["status_code"],
                "knowledge_mode": "RESEARCH_ONLY",
                "ollama_called": False
            })

        # ----------------------------------------------------
        # MODEL SELECTION
        #
        # Model selection is deliberately after the
        # deterministic failure branch.
        #
        # A failed research request can report its failure
        # even if Ollama is unavailable.
        # ----------------------------------------------------

        current_stage = "model_selection"

        try:
            selected_model, installed_models = select_model(data)

        except ValueError as error:
            return jsonify({
                "error": str(error),
                "request_id": request_id
            }), 400

        except RuntimeError as error:
            return jsonify({
                "error": str(error),
                "request_id": request_id
            }), 503

        safe_diagnostic(
            request_id,
            "model_selection",
            {
                "selected_model": selected_model,
                "default_model": DEFAULT_MODEL,
                "installed_models": installed_models
            }
        )

        # ----------------------------------------------------
        # SELECT MODEL KNOWLEDGE MODE
        # ----------------------------------------------------

        current_stage = "prompt_construction"

        if skip_research:

            knowledge_mode = "PRETRAINED_AUTHORIZED"

            system_prompt = build_pretrained_prompt(
                time_info,
                research_result
            )

        elif research_status == "SUCCESS":

            knowledge_mode = "RESEARCH_EVIDENCE"

            system_prompt = build_research_prompt(
                time_info,
                research_result
            )

        elif pretrained_authorized:

            knowledge_mode = "PRETRAINED_AUTHORIZED"

            system_prompt = build_pretrained_prompt(
                time_info,
                research_result
            )

        else:

            # This is for tasks classified as NOT REQUIRED
            # by the research service, such as text processing.

            knowledge_mode = "NO_RESEARCH_REQUIRED"

            system_prompt = build_normal_prompt(
                time_info
            )

        messages = build_model_messages(
            system_prompt,
            history
        )

        # ----------------------------------------------------
        # GENERATE ANSWER
        # ----------------------------------------------------

        current_stage = "ollama"

        safe_diagnostic(
            request_id,
            "ollama_start",
            {
                "model": selected_model,
                "knowledge_mode": knowledge_mode
            }
        )

        answer = ask_ollama(
            messages,
            selected_model,
            request_id=request_id
        )

        if not answer or not str(answer).strip():
            raise RuntimeError(
                "Ollama returned an empty answer."
            )

        answer = str(answer).strip()

        # ----------------------------------------------------
        # SAVE ANSWER
        # ----------------------------------------------------

        current_stage = "save_assistant_message"

        save_message(
            chat_id,
            "assistant",
            answer
        )

        # ----------------------------------------------------
        # COMPLETE
        # ----------------------------------------------------

        current_stage = "complete"

        duration = round(
            time.perf_counter() - request_started_at,
            3
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "SUCCESS",
                "model": selected_model,
                "knowledge_mode": knowledge_mode,
                "research_status": research_result["status"],
                "research_source": research_result["source"],
                "research_method": research_result["method"],
                "research_status_code": research_result["status_code"],
                "duration_seconds": duration
            }
        )

        return jsonify({
            "chat_id": chat_id,
            "chat_url": chat_url(chat_id),
            "request_id": request_id,
            "answer": answer,
            "model": selected_model,
            "title": get_chat(chat_id)["title"],
            "timestamp": time_info["utc_time"],
            "local_time": time_info["local_time"],
            "local_timestamp": time_info["local_iso"],
            "timezone": time_info["timezone"],
            "research_status": research_result["status"],
            "research_source": research_result["source"],
            "research_title": research_result["title"],
            "research_method": research_result["method"],
            "research_reason": research_result.get("reason", ""),
            "research_status_code": research_result["status_code"],
            "knowledge_mode": knowledge_mode,
            "ollama_called": True
        })

    except urllib.error.URLError as error:

        log_diagnostic_error(
            request_id,
            current_stage,
            error
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "FAILED",
                "stage": current_stage,
                "duration_seconds": round(
                    time.perf_counter() - request_started_at,
                    3
                )
            }
        )

        return jsonify({
            "error": f"Cannot connect to Ollama: {error}",
            "request_id": request_id
        }), 503

    except Exception as error:

        app.logger.exception(
            "AI request failed"
        )

        log_diagnostic_error(
            request_id,
            current_stage,
            error
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "FAILED",
                "stage": current_stage,
                "duration_seconds": round(
                    time.perf_counter() - request_started_at,
                    3
                )
            }
        )

        return jsonify({
            "error": f"AI request failed: {error}",
            "request_id": request_id
        }), 500


# ============================================================
# LOCAL DIAGNOSTIC API
# ============================================================

@app.get("/api/debug/diagnostics/status")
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


@app.get("/api/debug/diagnostics/recent")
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


@app.get(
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


@app.post("/api/debug/diagnostics/clear")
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
            "diagnostics": DIAGNOSTICS_ENABLED
        }
    })


# ============================================================
# ERROR HANDLING
# ============================================================

@app.errorhandler(RequestEntityTooLarge)
def handle_request_too_large(error):

    return jsonify({
        "error": "Request body too large."
    }), 413


@app.errorhandler(404)
def handle_not_found(error):

    if request.path.startswith("/api/"):
        return jsonify({
            "error": "Unknown endpoint."
        }), 404

    return error


# ============================================================
# FRONTEND
# ============================================================

@app.get("/")
def index():

    return send_from_directory(
        STATIC_DIR,
        "index.html"
    )


# ============================================================
# START SERVER
# ============================================================

if __name__ == "__main__":

    init_db()

    startup_time = get_time_info()

    print("=" * 60)
    print("POWERGAME AI — SIMPLE WORKING SERVER")
    print("=" * 60)
    print(f"Address: http://{HOST}:{PORT}")
    print(f"Default model: {DEFAULT_MODEL}")
    print(f"Timezone: {LOCAL_TIMEZONE}")
    print(f"Startup time: {startup_time['local_time']}")
    print("Research: User URL reading → SearXNG only")
    print("Search provider: SearXNG")
    print("Wikipedia: Removed")
    print("DDGS: Removed")
    print(
        "Knowledge policy: research evidence by default"
    )
    print(
        "Pretrained fallback: explicit user authorization only"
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
        )
    ).start()

    app.run(
        host=HOST,
        port=PORT,
        debug=False,
        threaded=True
    )
