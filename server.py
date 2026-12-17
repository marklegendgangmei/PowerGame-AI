import json
import threading
import uuid
import webbrowser
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from config import (
    STATIC_DIR,
    HOST,
    PORT,
    DEFAULT_MODEL,
    OLLAMA_URL,
)


# ============================================================
# APPLICATION
# ============================================================

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 2_000_000

# Conversations exist only in memory.
# They are cleared whenever the server stops.
chats = {}
chat_lock = threading.Lock()

MAX_HISTORY_MESSAGES = 40
OLLAMA_TIMEOUT = 300


# ============================================================
# OLLAMA
# ============================================================

def ask_model(messages):
    """Send the conversation directly to the local Ollama model."""
    payload = {
        "model": DEFAULT_MODEL,
        "messages": messages,
        "stream": False,
    }

    body = json.dumps(payload).encode("utf-8")
    req = Request(
        f"{OLLAMA_URL}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(req, timeout=OLLAMA_TIMEOUT) as response:
            result = json.loads(response.read().decode("utf-8"))

    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama error ({error.code}): {detail[:500]}")

    except URLError as error:
        raise RuntimeError(
            "Cannot connect to Ollama. Make sure Ollama is running locally."
        ) from error

    except TimeoutError as error:
        raise RuntimeError("The model request timed out.") from error

    answer = result.get("message", {}).get("content", "").strip()

    if not answer:
        raise RuntimeError("The model returned an empty response.")

    return answer


# ============================================================
# CONVERSATION HELPERS
# ============================================================

def make_title(message):
    title = " ".join(message.strip().split())
    return title[:48] + ("…" if len(title) > 48 else "")


def get_chat(chat_id):
    with chat_lock:
        return chats.get(chat_id)


# ============================================================
# HEALTH
# ============================================================

@app.get("/api/health")
def health():
    return jsonify({
        "status": "running",
        "model": DEFAULT_MODEL,
        "ollama": OLLAMA_URL,
        "internet_access": False,
        "conversation_storage": "memory_only",
    })


# ============================================================
# CONVERSATIONS — TEMPORARY, IN-MEMORY ONLY
# Keeps the current HTML/JavaScript interface working.
# No database and no persistent memory.
# ============================================================

@app.get("/api/chats")
def list_chats():
    with chat_lock:
        result = [
            {
                "id": chat["id"],
                "title": chat["title"],
                "updated_at": chat["updated_at"],
            }
            for chat in chats.values()
        ]

    result.sort(key=lambda item: item["updated_at"], reverse=True)
    return jsonify(result)


@app.post("/api/chats")
def create_chat():
    chat_id = str(uuid.uuid4())
    now = datetime.now().astimezone().isoformat()

    chat = {
        "id": chat_id,
        "title": "New conversation",
        "messages": [],
        "updated_at": now,
    }

    with chat_lock:
        chats[chat_id] = chat

    return jsonify({"id": chat_id, "title": chat["title"]}), 201


@app.get("/api/chats/<chat_id>/messages")
def get_chat_messages(chat_id):
    chat = get_chat(chat_id)

    if chat is None:
        return jsonify({"error": "Conversation not found."}), 404

    return jsonify(chat["messages"])


@app.delete("/api/chats/<chat_id>")
def delete_chat(chat_id):
    with chat_lock:
        if chat_id not in chats:
            return jsonify({"error": "Conversation not found."}), 404

        del chats[chat_id]

    return jsonify({"status": "deleted"})


# ============================================================
# CHAT
# ============================================================

@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    chat_id = data.get("chat_id")

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Please enter a message."}), 400

    if len(message) > 100_000:
        return jsonify({"error": "Message is too long."}), 400

    chat_data = get_chat(chat_id) if isinstance(chat_id, str) else None

    if chat_data is None:
        return jsonify({"error": "Conversation not found. Start a new chat."}), 404

    user_message = {"role": "user", "content": message.strip()}

    # Build a bounded conversation context for the local model.
    with chat_lock:
        history = list(chat_data["messages"])

    model_messages = history[-MAX_HISTORY_MESSAGES:] + [user_message]

    try:
        answer = ask_model(model_messages)
    except RuntimeError as error:
        return jsonify({"error": str(error)}), 502

    assistant_message = {"role": "assistant", "content": answer}
    now = datetime.now().astimezone().isoformat()

    with chat_lock:
        # Confirm the conversation still exists before saving the exchange.
        current = chats.get(chat_id)
        if current is None:
            return jsonify({"error": "Conversation was deleted."}), 404

        current["messages"].extend([user_message, assistant_message])

        if current["title"] == "New conversation":
            current["title"] = make_title(message)

        current["updated_at"] = now
        title = current["title"]

    return jsonify({
        "answer": answer,
        "title": title,
        "model": DEFAULT_MODEL,
    })


# ============================================================
# FRONTEND
# ============================================================

@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


# ============================================================
# ERROR HANDLING
# ============================================================

@app.errorhandler(RequestEntityTooLarge)
def handle_request_too_large(error):
    return jsonify({"error": "Request body too large."}), 413


@app.errorhandler(404)
def handle_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Unknown endpoint."}), 404
    return error


# ============================================================
# START SERVER
# ============================================================

if __name__ == "__main__":
    print("=" * 56)
    print("POWERGAME AI — LOCAL MODEL SERVER")
    print("=" * 56)
    print(f"Application: http://{HOST}:{PORT}")
    print(f"Model: {DEFAULT_MODEL}")
    print(f"Ollama: {OLLAMA_URL}")
    print("Internet access: Disabled")
    print("Web research: Removed")
    print("Database: Removed")
    print("Conversation storage: Temporary memory only")
    print("=" * 56)

    threading.Timer(
        1.0,
        lambda: webbrowser.open(f"http://{HOST}:{PORT}"),
    ).start()

    app.run(
        host=HOST,
        port=PORT,
        debug=False,
        threaded=True,
    )
