"""Dedicated SearXNG HTTP API client for POWERGAME AI."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request

from config import (
    MAX_SEARXNG_RESPONSE_SIZE,
    MAX_SEARCH_QUERY_CHARS,
    MAX_WEB_SEARCH_RESULTS,
    SEARXNG_CATEGORIES,
    SEARXNG_LANGUAGE,
    SEARXNG_TIMEOUT,
    SEARXNG_URL,
)
from diagnostics import DIAGNOSTICS_ENABLED, emit as diagnostic_emit

USER_AGENT = "POWERGAME-AI/1.0"


class SearXNGError(RuntimeError):
    """SearXNG request or response failure with optional HTTP status."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _diagnostic(request_id: str | None, event: str, data: dict) -> None:
    if not DIAGNOSTICS_ENABLED:
        return
    try:
        diagnostic_emit(request_id, event, data)
    except Exception:
        pass


def _endpoint() -> str:
    base = str(SEARXNG_URL or "").strip()
    if not base:
        raise SearXNGError("SearXNG endpoint is not configured.")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme.lower() not in ("http", "https"):
        raise SearXNGError("SEARXNG_URL must use HTTP or HTTPS.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise SearXNGError("SEARXNG_URL must contain a valid host and no credentials.")
    if parsed.query or parsed.fragment:
        raise SearXNGError("SEARXNG_URL must not contain a query string or fragment.")
    try:
        parsed.port
    except ValueError as error:
        raise SearXNGError("SEARXNG_URL contains an invalid port.") from error
    path = parsed.path.rstrip("/")
    if not path.endswith("/search"):
        path = f"{path}/search" if path else "/search"
    return urllib.parse.urlunsplit((
        parsed.scheme.lower(), parsed.netloc, path, "", ""
    ))


def _http_error_message(status_code: int, reason: str) -> str:
    if status_code == 403:
        return (
            "SearXNG returned HTTP 403. Its JSON API format is not enabled. "
            "Add 'json' under search.formats in settings.yml and restart SearXNG."
        )
    if status_code == 429:
        return (
            "SearXNG returned HTTP 429. The instance rate limiter rejected "
            "the request; inspect the SearXNG limiter configuration and logs."
        )
    return f"SearXNG returned HTTP {status_code}: {reason}."


def _decode_payload(raw: bytes, content_type: str) -> dict:
    if not raw:
        raise SearXNGError("SearXNG returned an empty response.")
    if "json" not in str(content_type or "").lower():
        raise SearXNGError(
            "SearXNG did not return JSON. Confirm format=json is enabled "
            "and that the endpoint is not returning an HTML challenge page."
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SearXNGError("SearXNG returned malformed JSON.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise SearXNGError("SearXNG JSON response has no valid results array.")
    return payload


def search(
    query: str,
    max_results: int | None = None,
    request_id: str | None = None,
) -> list[dict]:
    """Call the documented POST /search API and return result rows."""
    query = str(query or "").strip()[:MAX_SEARCH_QUERY_CHARS]
    if not query:
        return []
    try:
        limit = int(max_results if max_results is not None else MAX_WEB_SEARCH_RESULTS)
    except (TypeError, ValueError):
        limit = MAX_WEB_SEARCH_RESULTS
    limit = max(1, min(limit, MAX_WEB_SEARCH_RESULTS))

    endpoint = _endpoint()
    form = {"q": query, "format": "json"}
    if SEARXNG_CATEGORIES:
        form["categories"] = SEARXNG_CATEGORIES
    if SEARXNG_LANGUAGE:
        form["language"] = SEARXNG_LANGUAGE
    body = urllib.parse.urlencode(form).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    _diagnostic(request_id, "searxng_request_started", {
        "endpoint": endpoint,
        "method": "POST",
        "format": "json",
        "query_characters": len(query),
        "requested_results": limit,
    })

    try:
        with urllib.request.urlopen(request, timeout=SEARXNG_TIMEOUT) as response:
            status = getattr(response, "status", 200)
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(MAX_SEARXNG_RESPONSE_SIZE + 1)
    except urllib.error.HTTPError as error:
        message = _http_error_message(error.code, str(error.reason))
        _diagnostic(request_id, "searxng_request_failed", {
            "stage": "http", "status_code": error.code, "error": message
        })
        raise SearXNGError(message, status_code=error.code) from error
    except urllib.error.URLError as error:
        message = f"SearXNG connection failed: {error.reason}"
        _diagnostic(request_id, "searxng_request_failed", {
            "stage": "connection", "error_type": type(error).__name__,
            "error": str(error.reason)
        })
        raise SearXNGError(message) from error
    except (TimeoutError, socket.timeout) as error:
        message = "SearXNG request timed out."
        _diagnostic(request_id, "searxng_request_failed", {
            "stage": "timeout", "error_type": type(error).__name__
        })
        raise SearXNGError(message) from error
    except OSError as error:
        message = f"SearXNG network error: {error}"
        _diagnostic(request_id, "searxng_request_failed", {
            "stage": "network", "error_type": type(error).__name__,
            "error": str(error)
        })
        raise SearXNGError(message) from error

    if status != 200:
        message = _http_error_message(int(status), "unexpected response")
        raise SearXNGError(message, status_code=int(status))
    if len(raw) > MAX_SEARXNG_RESPONSE_SIZE:
        raise SearXNGError(
            f"SearXNG response exceeded the {MAX_SEARXNG_RESPONSE_SIZE}-byte limit."
        )

    payload = _decode_payload(raw, content_type)
    rows = [row for row in payload["results"] if isinstance(row, dict)]
    unresponsive = payload.get("unresponsive_engines")
    _diagnostic(request_id, "searxng_response_received", {
        "status_code": status,
        "content_type": content_type,
        "response_bytes": len(raw),
        "result_count": len(rows),
        "returned_count": min(len(rows), limit),
        "unresponsive_engine_count": (
            len(unresponsive) if isinstance(unresponsive, list) else 0
        ),
    })
    return rows[:limit]
