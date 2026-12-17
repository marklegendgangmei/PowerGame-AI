
import time
import urllib.error

from flask import (
    Blueprint,
    current_app,
    jsonify,
    request,
    send_from_directory,
)

from config import (
    STATIC_DIR,
    HOST,
    PORT,
    DEFAULT_MODEL,
)

from database import (
    create_chat,
    get_chats,
    get_chat,
    get_messages,
    get_full_chat,
    save_message,
    update_chat_title,
    delete_chat,
    search_chats,
)

from diagnostics import (
    new_request_id,
)

from services.time_service import (
    get_time_info,
    utc_time,
)

from services.ollama_service import (
    safe_diagnostic,
    get_installed_models,
    ask_ollama,
)

from services.research_service import (
    research,
    extract_urls,
)

from services.conversation_gate import (
    classify_intent,
)

from services.prompt_service import (
    build_research_prompt,
    build_pretrained_prompt,
    build_normal_prompt,
    build_model_messages,
)

from services.request_mode_service import (
    explicitly_authorizes_pretrained_knowledge,
    explicitly_requests_no_research,
    explicitly_requests_research_again,
)

from services.research_response_service import (
    normalize_research_result,
    get_research_failure_reason,
    build_research_failure_answer,
)


chat_bp = Blueprint("chat", __name__)


# ============================================================
# CHAT HELPERS
# ============================================================

def chat_url(chat_id):
    return f"http://{HOST}:{PORT}/chat/{chat_id}"


def log_diagnostic_error(request_id, stage, error):
    safe_diagnostic(
        request_id,
        "request_error",
        {
            "stage": stage,
            "error_type": type(error).__name__,
            "error": str(error),
        },
    )


def build_safe_research_failure_result(result):
    """
    Preserve the research status while removing internal exception
    details from the response shown to the user.
    """

    safe_result = dict(result or {})
    status = str(
        safe_result.get("status") or "UNKNOWN"
    ).strip().upper()

    safe_reasons = {
        "READ FAILED": (
            "The supplied webpage could not be retrieved and processed."
        ),
        "SEARCH FAILED": (
            "The research service could not complete the search."
        ),
        "NO ADEQUATE EVIDENCE": (
            "The retrieved material did not contain sufficient "
            "verified evidence to answer the question."
        ),
        "INVALID RESULT": (
            "The research service returned an invalid result."
        ),
    }

    safe_reason = safe_reasons.get(
        status,
        "The research process did not produce verified evidence."
    )

    # Keep actionable retrieval diagnostics visible. The previous code
    # replaced every READ FAILED detail with a generic sentence, hiding
    # whether the publisher returned 403, timed out, or failed extraction.
    if status == "READ FAILED":
        detail = str(
            safe_result.get("reason") or ""
        ).strip()
        if detail:
            safe_reason += " Retrieval detail: " + detail[:600]

    safe_result["reason"] = safe_reason
    safe_result["errors"] = []

    return safe_result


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


def build_conversation_system_prompt(time_info, intent):
    system_prompt = build_normal_prompt(time_info)

    if intent == "CLARIFICATION_REQUIRED":
        system_prompt += """

CONVERSATION GATE: CLARIFICATION REQUIRED

The conversation classifier determined that the latest request
needs clarification before it can be answered reliably.

Ask the user one concise, direct clarifying question.

Do not guess what the user intended.
Do not begin factual research.
Do not answer a different question.
"""

    return system_prompt


def classify_request(user_message, history, request_id):
    """
    Classify the latest user message using the preceding
    conversation context.

    Only FACTUAL_RESEARCH is allowed to enter the research route.
    Any invalid classification or unexpected failure defaults
    safely to clarification.
    """

    recent_history = [
        item
        for item in history[:-1][-4:]
        if item.get("role") in ("user", "assistant")
    ]

    try:
        result = classify_intent(
            latest_message=user_message,
            recent_history=recent_history,
            request_id=request_id,
        )

        if not isinstance(result, dict):
            raise ValueError(
                "Conversation gate returned an invalid result."
            )

        intent = str(
            result.get("intent") or ""
        ).strip().upper()

        route = str(
            result.get("route") or ""
        ).strip().upper()

        method = str(
            result.get("method") or ""
        ).strip().upper()

        valid_intents = {
            "CONVERSATIONAL",
            "CONTENT_TRANSFORMATION",
            "CREATIVE_GENERATION",
            "CONTEXTUAL_RESPONSE",
            "CLARIFICATION_REQUIRED",
            "FACTUAL_RESEARCH",
        }

        if intent not in valid_intents:
            raise ValueError(
                "Conversation gate returned an unknown intent."
            )

        # Enforce the routing rule independently of the
        # classifier's route field.
        if intent == "FACTUAL_RESEARCH" and route == "RESEARCH":
            return {
                "intent": intent,
                "route": "RESEARCH",
                "method": method or "UNKNOWN",
            }

        if intent == "FACTUAL_RESEARCH":
            # A factual-research classification without an
            # explicit research route is treated as clarification.
            return {
                "intent": "CLARIFICATION_REQUIRED",
                "route": "CONVERSATION",
                "method": "FAIL_SAFE",
            }

        return {
            "intent": intent,
            "route": "CONVERSATION",
            "method": method or "UNKNOWN",
        }

    except Exception as error:
        current_app.logger.exception(
            "Conversation gate failed."
        )

        safe_diagnostic(
            request_id,
            "conversation_gate_failure",
            {
                "error_type": type(error).__name__,
                "error": str(error),
                "fallback": "CLARIFICATION_REQUIRED",
            },
        )

        return {
            "intent": "CLARIFICATION_REQUIRED",
            "route": "CONVERSATION",
            "method": "FAIL_SAFE",
        }


# ============================================================
# CHAT URL AND CONVERSATION RETRIEVAL
# ============================================================

@chat_bp.get("/chat/<int:chat_id>")
def open_chat_url(chat_id):
    if not get_chat(chat_id):
        return jsonify({
            "error": "Conversation not found."
        }), 404

    return send_from_directory(
        STATIC_DIR,
        "index.html",
    )


@chat_bp.get("/api/chats/<int:chat_id>")
def retrieve_full_chat(chat_id):
    result = get_full_chat(chat_id)

    if not result:
        return jsonify({
            "error": "Conversation not found."
        }), 404

    result["url"] = chat_url(chat_id)

    return jsonify(result)


@chat_bp.get("/api/chats/<int:chat_id>/messages")
def chat_messages(chat_id):
    if not get_chat(chat_id):
        return jsonify({
            "error": "Conversation not found."
        }), 404

    return jsonify(
        get_messages(chat_id)
    )


@chat_bp.get("/api/chats/search")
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
            "results": results,
        })

    except Exception as error:
        current_app.logger.exception(
            "Chat search failed."
        )

        return jsonify({
            "error": str(error)
        }), 500


# ============================================================
# CHAT CREATION AND MANAGEMENT
# ============================================================

@chat_bp.get("/api/chats")
def list_chats():
    chats = get_chats()

    for item in chats:
        item["url"] = chat_url(item["id"])

    return jsonify(chats)


@chat_bp.post("/api/chats")
def new_chat():
    chat_id = create_chat()

    return jsonify({
        "id": chat_id,
        "url": chat_url(chat_id),
    }), 201


@chat_bp.delete("/api/chats/<int:chat_id>")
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

@chat_bp.post("/api/chat")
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
            "timestamp": utc_time(),
        },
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
                "message_characters": len(user_message),
            },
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
            user_message,
        )

        history = get_messages(chat_id)

        if len(history) == 1:
            title = user_message.replace(
                "\n", " "
            )[:65]

            update_chat_title(
                chat_id,
                title,
            )

        # ----------------------------------------------------
        # CONVERSATION GATE
        # ----------------------------------------------------

        current_stage = "conversation_gate"

        # An explicitly supplied URL takes priority over the
        # conversation classifier and enters direct URL research.
        # research() detects the URL and reads that source first.
        user_urls = extract_urls(user_message)

        if user_urls:
            classification = {
                "intent": "FACTUAL_RESEARCH",
                "route": "RESEARCH",
                "method": "USER_URL_OVERRIDE",
            }
        else:
            classification = classify_request(
                user_message,
                history,
                request_id,
            )

        intent = classification["intent"]
        route = classification["route"]
        classification_method = classification["method"]

        # This is the enforcement point:
        # only FACTUAL_RESEARCH may enter the research pipeline.
        factual_research = (
            intent == "FACTUAL_RESEARCH"
            and route == "RESEARCH"
        )

        safe_diagnostic(
            request_id,
            "conversation_gate",
            {
                "intent": intent,
                "route": route,
                "method": classification_method,
                "factual_research": factual_research,
                "user_url_count": len(user_urls),
            },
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
            factual_research
            and not user_urls
            and pretrained_authorized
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
                "skip_research": skip_research,
                "factual_research": factual_research,
            },
        )

        # ----------------------------------------------------
        # INITIAL RESEARCH RESULT
        # ----------------------------------------------------

        research_result = {
            "status": "NOT REQUIRED",
            "evidence": "",
            "source": "",
            "title": "",
            "method": "",
            "reason": "",
            "status_code": None,
            "errors": [],
        }

        # ----------------------------------------------------
        # RESEARCH
        #
        # Only the FACTUAL_RESEARCH route can reach this block.
        # ----------------------------------------------------

        if factual_research and not skip_research:
            current_stage = "research"

            safe_diagnostic(
                request_id,
                "research_start",
                {
                    "policy": (
                        "USER_URL_FIRST_THEN_SEARXNG_ONLY"
                    ),
                    "intent": intent,
                },
            )

            try:
                research_result = normalize_research_result(
                    research(
                        user_message,
                        request_id=request_id,
                    )
                )

            except Exception as error:
                current_app.logger.exception(
                    "Research pipeline failed."
                )

                log_diagnostic_error(
                    request_id,
                    current_stage,
                    error,
                )

                research_result = {
                    "status": "SEARCH FAILED",
                    "evidence": "",
                    "source": "",
                    "title": "",
                    "method": "",
                    "reason": (
                        "The research process did not produce "
                        "verified evidence."
                    ),
                    "status_code": getattr(
                        error,
                        "status_code",
                        None,
                    ),
                    "errors": [],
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
                    ),
                },
            )

        # ----------------------------------------------------
        # VALIDATE RESEARCH RESULT
        # ----------------------------------------------------

        research_status = research_result["status"]

        if (
            factual_research
            and research_status == "SUCCESS"
            and not research_result["evidence"]
        ):
            research_result["status"] = (
                "NO ADEQUATE EVIDENCE"
            )

            research_result["reason"] = (
                "The research service reported success but returned "
                "no usable evidence."
            )

            research_status = "NO ADEQUATE EVIDENCE"

        # ----------------------------------------------------
        # DETERMINISTIC RESEARCH FAILURE
        #
        # If factual research fails and the user has not
        # explicitly authorized pretrained knowledge, do not
        # call Ollama to generate a factual answer.
        # ----------------------------------------------------

        deterministic_failure = (
            factual_research
            and not skip_research
            and research_status not in (
                "SUCCESS",
                "NOT REQUIRED",
            )
            and not pretrained_authorized
        )

        if deterministic_failure:
            current_stage = "deterministic_research_failure"

            safe_failure_result = build_safe_research_failure_result(
                research_result
            )

            answer = build_research_failure_answer(
                safe_failure_result
            )

            save_message(
                chat_id,
                "assistant",
                answer,
            )

            duration = round(
                time.perf_counter() - request_started_at,
                3,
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
                    "duration_seconds": duration,
                },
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
                    safe_failure_result
                ),
                "research_status_code": research_result["status_code"],
                "knowledge_mode": "RESEARCH_ONLY",
                "ollama_called": False,
                "intent": intent,
                "route": route,
                "classification_method": classification_method,
            })

        # ----------------------------------------------------
        # MODEL SELECTION
        # ----------------------------------------------------

        current_stage = "model_selection"

        try:
            selected_model, installed_models = select_model(data)

        except ValueError as error:
            return jsonify({
                "error": str(error),
                "request_id": request_id,
            }), 400

        except RuntimeError as error:
            return jsonify({
                "error": str(error),
                "request_id": request_id,
            }), 503

        safe_diagnostic(
            request_id,
            "model_selection",
            {
                "selected_model": selected_model,
                "default_model": DEFAULT_MODEL,
                "installed_models": installed_models,
            },
        )

        # ----------------------------------------------------
        # SELECT PROMPT AND KNOWLEDGE MODE
        # ----------------------------------------------------

        current_stage = "prompt_construction"

        if factual_research and skip_research:
            knowledge_mode = "PRETRAINED_AUTHORIZED"

            system_prompt = build_pretrained_prompt(
                time_info,
                research_result,
                failure_reason=get_research_failure_reason(
                    research_result
                ),
            )

        elif factual_research and research_status == "SUCCESS":
            knowledge_mode = "RESEARCH_EVIDENCE"

            system_prompt = build_research_prompt(
                time_info,
                research_result,
            )

        elif factual_research and pretrained_authorized:
            knowledge_mode = "PRETRAINED_AUTHORIZED"

            system_prompt = build_pretrained_prompt(
                time_info,
                research_result,
                failure_reason=get_research_failure_reason(
                    research_result
                ),
            )

        else:
            knowledge_mode = "NO_RESEARCH_REQUIRED"

            system_prompt = build_conversation_system_prompt(
                time_info,
                intent,
            )

        messages = build_model_messages(
            system_prompt,
            history,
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
                "knowledge_mode": knowledge_mode,
                "intent": intent,
            },
        )

        answer = ask_ollama(
            messages,
            selected_model,
            request_id=request_id,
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
            answer,
        )

        # ----------------------------------------------------
        # COMPLETE
        # ----------------------------------------------------

        current_stage = "complete"

        duration = round(
            time.perf_counter() - request_started_at,
            3,
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "SUCCESS",
                "model": selected_model,
                "knowledge_mode": knowledge_mode,
                "intent": intent,
                "route": route,
                "research_status": research_result["status"],
                "research_source": research_result["source"],
                "research_method": research_result["method"],
                "research_status_code": research_result["status_code"],
                "duration_seconds": duration,
            },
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
            "ollama_called": True,
            "intent": intent,
            "route": route,
            "classification_method": classification_method,
        })

    except urllib.error.URLError as error:
        log_diagnostic_error(
            request_id,
            current_stage,
            error,
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "FAILED",
                "stage": current_stage,
                "duration_seconds": round(
                    time.perf_counter() - request_started_at,
                    3,
                ),
            },
        )

        return jsonify({
            "error": (
                "Cannot connect to Ollama. Check that the Ollama "
                "service is running and try again."
            ),
            "request_id": request_id,
        }), 503

    except Exception as error:
        current_app.logger.exception(
            "AI request failed."
        )

        log_diagnostic_error(
            request_id,
            current_stage,
            error,
        )

        safe_diagnostic(
            request_id,
            "request_complete",
            {
                "status": "FAILED",
                "stage": current_stage,
                "duration_seconds": round(
                    time.perf_counter() - request_started_at,
                    3,
                ),
            },
        )

        return jsonify({
            "error": (
                "The AI request could not be completed. "
                "Check the diagnostic log using the request ID."
            ),
            "request_id": request_id,
        }), 500
