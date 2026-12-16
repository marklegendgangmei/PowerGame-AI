
import json
import os
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse

from database import (
    init_db,
    create_chat,
    get_chats,
    get_chat,
    get_messages,
    save_message,
    update_chat_title,
    delete_chat
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

HOST = "127.0.0.1"
PORT = 8765

OLLAMA_URL = os.environ.get(
    "OLLAMA_URL",
    "http://127.0.0.1:11434"
)

OLLAMA_MODEL = os.environ.get(
    "OLLAMA_MODEL",
    "qwen3:8b"
)


def ask_ollama(messages):
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0.7
        }
    }

    body = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=300) as response:
        result = json.loads(response.read().decode("utf-8"))

    answer = result.get("message", {}).get("content", "").strip()

    if not answer:
        raise RuntimeError("Ollama returned an empty response.")

    return answer


class PowerGameHandler(SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=STATIC_DIR,
            **kwargs
        )

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))

        if length > 2_000_000:
            raise ValueError("Request body too large.")

        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/api/health":
            return self.send_json({
                "status": "running",
                "model": OLLAMA_MODEL
            })

        if path == "/api/chats":
            return self.send_json(get_chats())

        if path.startswith("/api/chats/") and path.endswith("/messages"):
            try:
                chat_id = int(path.split("/")[3])

                if not get_chat(chat_id):
                    return self.send_json(
                        {"error": "Conversation not found."}, 404
                    )

                return self.send_json(get_messages(chat_id))

            except (ValueError, IndexError):
                return self.send_json(
                    {"error": "Invalid conversation ID."}, 400
                )

        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path

        try:
            data = self.read_json()
        except Exception as error:
            return self.send_json({"error": str(error)}, 400)

        if path == "/api/chats":
            chat_id = create_chat()
            return self.send_json({"id": chat_id}, 201)

        if path == "/api/chat":
            try:
                chat_id = int(data.get("chat_id", 0))
                user_message = str(data.get("message", "")).strip()

                if not user_message:
                    return self.send_json(
                        {"error": "Message cannot be empty."}, 400
                    )

                if len(user_message) > 50000:
                    return self.send_json(
                        {"error": "Message is too long."}, 400
                    )

                chat = get_chat(chat_id)

                if not chat:
                    return self.send_json(
                        {"error": "Conversation not found."}, 404
                    )

                save_message(chat_id, "user", user_message)

                history = get_messages(chat_id)

                if len(history) == 1:
                    title = user_message.replace("\n", " ")[:65]
                    update_chat_title(chat_id, title)

                messages = [
                    {
                        "role": item["role"],
                        "content": item["content"]
                    }
                    for item in get_messages(chat_id)
                ]

                answer = ask_ollama(messages)

                save_message(chat_id, "assistant", answer)

                return self.send_json({
                    "chat_id": chat_id,
                    "answer": answer,
                    "title": get_chat(chat_id)["title"]
                })

            except urllib.error.URLError as error:
                return self.send_json({
                    "error": f"Cannot connect to Ollama: {error}"
                }, 503)

            except Exception as error:
                return self.send_json({
                    "error": f"AI request failed: {error}"
                }, 500)

        return self.send_json({"error": "Unknown endpoint."}, 404)

    def do_DELETE(self):
        path = urlparse(self.path).path

        if path.startswith("/api/chats/"):
            try:
                chat_id = int(path.split("/")[3])

                if not get_chat(chat_id):
                    return self.send_json(
                        {"error": "Conversation not found."}, 404
                    )

                delete_chat(chat_id)
                return self.send_json({"success": True})

            except (ValueError, IndexError):
                return self.send_json(
                    {"error": "Invalid conversation ID."}, 400
                )

        return self.send_json({"error": "Unknown endpoint."}, 404)


if __name__ == "__main__":
    init_db()

    server = ThreadingHTTPServer(
        (HOST, PORT),
        PowerGameHandler
    )

    print("=" * 50)
    print("POWERGAME AI SERVER")
    print("=" * 50)
    print(f"Address: http://{HOST}:{PORT}")
    print(f"Ollama model: {OLLAMA_MODEL}")
    print("Server is running. Press CTRL+C to stop.")
    print("=" * 50)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer shutting down.")
        server.server_close()
