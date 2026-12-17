import os
from zoneinfo import ZoneInfo


# ============================================================
# APPLICATION PATHS
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


# ============================================================
# SERVER CONFIGURATION
# ============================================================

HOST = "127.0.0.1"
PORT = 8765


# ============================================================
# OLLAMA CONFIGURATION
# ============================================================

OLLAMA_URL = os.environ.get(
    "OLLAMA_URL",
    "http://127.0.0.1:11434"
).rstrip("/")

DEFAULT_MODEL = os.environ.get(
    "OLLAMA_MODEL",
    "qwen2.5:7b"
)

# Conservative configured context budget for research examination.
# This is not an automatic measurement of the model's actual context size.
MODEL_CONTEXT_WINDOW = int(os.environ.get("MODEL_CONTEXT_WINDOW", "4096"))


# ============================================================
# WEB RESEARCH CONFIGURATION
# ============================================================

USER_AGENT = "POWERGAME-AI/1.0"
MAX_PAGE_SIZE = 5_000_000
MAX_SEARCH_QUERY_CHARS = 1000
MAX_WEB_SEARCH_RESULTS = 10

SEARXNG_URL = os.environ.get(
    "SEARXNG_URL",
    "http://127.0.0.1:8080"
).strip().rstrip("/")
SEARXNG_TIMEOUT = int(os.environ.get("SEARXNG_TIMEOUT", "20"))
SEARXNG_CATEGORIES = os.environ.get("SEARXNG_CATEGORIES", "general").strip()
SEARXNG_LANGUAGE = os.environ.get("SEARXNG_LANGUAGE", "en").strip()
MAX_SEARXNG_RESPONSE_SIZE = int(
    os.environ.get("MAX_SEARXNG_RESPONSE_SIZE", "2000000")
)


# ============================================================
# EVIDENCE EXAMINATION CONFIGURATION
# ============================================================

RESEARCH_WINDOW_CHARS = int(os.environ.get("RESEARCH_WINDOW_CHARS", "1400"))
RESEARCH_WINDOW_OVERLAP = int(os.environ.get("RESEARCH_WINDOW_OVERLAP", "250"))
RESEARCH_BATCH_CONTEXT_FRACTION = float(
    os.environ.get("RESEARCH_BATCH_CONTEXT_FRACTION", "0.75")
)
RESEARCH_RESPONSE_RESERVE = int(
    os.environ.get("RESEARCH_RESPONSE_RESERVE", "700")
)
MAX_RESEARCH_DOCUMENTS = min(
    MAX_WEB_SEARCH_RESULTS,
    max(1, int(os.environ.get("MAX_RESEARCH_DOCUMENTS", "3")))
)
MAX_RESEARCH_WINDOWS_PER_DOCUMENT = max(
    1,
    int(os.environ.get("MAX_RESEARCH_WINDOWS_PER_DOCUMENT", "4"))
)

if MODEL_CONTEXT_WINDOW < 2048:
    raise ValueError("MODEL_CONTEXT_WINDOW must be at least 2048 tokens.")
if RESEARCH_WINDOW_CHARS < 500:
    raise ValueError("RESEARCH_WINDOW_CHARS must be at least 500 characters.")
if not 0 <= RESEARCH_WINDOW_OVERLAP < RESEARCH_WINDOW_CHARS:
    raise ValueError("RESEARCH_WINDOW_OVERLAP must be smaller than RESEARCH_WINDOW_CHARS.")
if not 0.25 <= RESEARCH_BATCH_CONTEXT_FRACTION <= 0.85:
    raise ValueError("RESEARCH_BATCH_CONTEXT_FRACTION must be between 0.25 and 0.85.")


# ============================================================
# TIMEZONE CONFIGURATION
# ============================================================

LOCAL_TIMEZONE = ZoneInfo(
    os.environ.get("POWERGAME_TIMEZONE", "Asia/Kolkata")
)
