
import json
import time
import urllib.request

from config import OLLAMA_URL

from diagnostics import (
    DIAGNOSTICS_ENABLED,
    emit as diagnostic_emit
)


# ============================================================
# DIAGNOSTIC HELPER
# ============================================================

def safe_diagnostic(request_id, event, data=None):

    if not DIAGNOSTICS_ENABLED:
        return

    try:
        diagnostic_emit(
            request_id,
            event,
            data or {}
        )
    except Exception:
        pass


# ============================================================
# OLLAMA MODEL MANAGEMENT
# ============================================================

def get_installed_models():

    ollama_request = urllib.request.Request(
        f"{OLLAMA_URL}/api/tags",
        headers={
            "Content-Type": "application/json"
        }
    )

    with urllib.request.urlopen(
        ollama_request,
        timeout=15
    ) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    return [
        model["name"]
        for model in result.get("models", [])
        if model.get("name")
    ]


# ============================================================
# OLLAMA CHAT GENERATION
# ============================================================

def call_ollama(
    messages,
    model,
    temperature=0.7,
    timeout=300
):

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "temperature": temperature
        }
    }

    body = json.dumps(payload).encode("utf-8")

    ollama_request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=body,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        ollama_request,
        timeout=timeout
    ) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    answer = result.get(
        "message", {}
    ).get("content", "").strip()

    if not answer:
        raise RuntimeError(
            "Ollama returned an empty response."
        )

    return answer, result


# ============================================================
# OLLAMA REQUEST WITH DIAGNOSTICS
# ============================================================

def ask_ollama(messages, model, request_id=None):

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0.7
        }
    }

    safe_diagnostic(
        request_id,
        "ollama_request",
        {
            "model": model,
            "message_count": len(messages),
            "payload": payload
        }
    )

    started_at = time.perf_counter()

    try:

        answer, result = call_ollama(
            messages,
            model,
            temperature=0.7,
            timeout=300
        )

        duration = round(
            time.perf_counter() - started_at,
            3
        )

        safe_diagnostic(
            request_id,
            "ollama_response",
            {
                "model": model,
                "answer": answer,
                "duration_seconds": duration,
                "prompt_eval_count": result.get(
                    "prompt_eval_count"
                ),
                "eval_count": result.get(
                    "eval_count"
                )
            }
        )

        return answer

    except Exception as error:

        safe_diagnostic(
            request_id,
            "request_error",
            {
                "stage": "ollama",
                "error_type": type(error).__name__,
                "error": str(error),
                "duration_seconds": round(
                    time.perf_counter() - started_at,
                    3
                )
            }
        )

        raise
