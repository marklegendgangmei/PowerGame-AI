
import json
import re
import socket
import ipaddress
import urllib.request
import urllib.parse
import urllib.error

from html.parser import HTMLParser

import trafilatura

from config import (
    USER_AGENT,
    MAX_PAGE_SIZE,
    MAX_SEARCH_QUERY_CHARS,
    MAX_WEB_SEARCH_RESULTS,
    SEARXNG_URL,
    SEARXNG_TIMEOUT
)


# ============================================================
# WEB RESEARCH LIMITS
# ============================================================

MAX_REDIRECTS = 5
WEB_REQUEST_TIMEOUT = 25
MAX_SEARXNG_RESPONSE_SIZE = 2_000_000

SUPPORTED_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain"
)


# ============================================================
# SEARXNG EXCEPTION
# ============================================================

class SearXNGError(RuntimeError):
    """
    SearXNG-specific exception that preserves the HTTP status.

    The research layer uses status_code to distinguish
    HTTP 404 from other provider failures.
    """

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


# ============================================================
# SAFE URL VALIDATION
# ============================================================

def validate_public_url(url):
    """
    Validate an HTTP/HTTPS URL and reject non-public destinations.

    Used for user-supplied URLs and URLs discovered through
    SearXNG search.
    """

    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL is empty or invalid.")

    parsed = urllib.parse.urlparse(url.strip())

    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(
            "Only HTTP and HTTPS URLs are supported."
        )

    hostname = parsed.hostname

    if not hostname:
        raise ValueError("Invalid hostname.")

    if parsed.username or parsed.password:
        raise ValueError(
            "URLs containing credentials are not allowed."
        )

    try:
        port = parsed.port or (
            443 if parsed.scheme.lower() == "https" else 80
        )
    except ValueError as error:
        raise ValueError("Invalid URL port.") from error

    try:

        addresses = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM
        )

        if not addresses:
            raise ValueError(
                "Hostname did not resolve to an IP address."
            )

        for address in addresses:

            ip_address = ipaddress.ip_address(
                address[4][0].split("%")[0]
            )

            if not ip_address.is_global:
                raise ValueError(
                    "Access to local or non-public network "
                    "addresses is blocked."
                )

    except socket.gaierror as error:

        raise ValueError(
            f"Could not resolve hostname: {error}"
        ) from error

    return True


# ============================================================
# SAFE REDIRECT HANDLING
# ============================================================

class SafeRedirectHandler(
    urllib.request.HTTPRedirectHandler
):
    """
    Validate every redirect destination before following it.
    """

    max_redirections = MAX_REDIRECTS
    max_repeats = 2

    def redirect_request(
        self, req, fp, code, msg, headers, newurl
    ):

        validate_public_url(newurl)

        return super().redirect_request(
            req,
            fp,
            code,
            msg,
            headers,
            newurl
        )


# ============================================================
# HTML FALLBACK EXTRACTION
# ============================================================

class VisibleTextParser(HTMLParser):
    """
    Basic HTML text extractor used when Trafilatura
    cannot extract readable content.
    """

    BLOCKED_TAGS = {
        "script",
        "style",
        "noscript",
        "svg",
        "iframe",
        "template"
    }

    BLOCK_TAGS = {
        "address",
        "article",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "li",
        "main",
        "ol",
        "p",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul"
    }

    def __init__(self):
        super().__init__()

        self.parts = []
        self.blocked_depth = 0

    def handle_starttag(self, tag, attrs):

        tag = tag.lower()

        if tag in self.BLOCKED_TAGS:
            self.blocked_depth += 1
            return

        if not self.blocked_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):

        tag = tag.lower()

        if tag in self.BLOCKED_TAGS and self.blocked_depth:
            self.blocked_depth -= 1
            return

        if not self.blocked_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):

        if not self.blocked_depth and data.strip():
            self.parts.append(data.strip())

    def get_text(self):

        text = " ".join(self.parts)

        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text.strip()


# ============================================================
# WEBPAGE CONTENT EXTRACTION
# ============================================================

def extract_webpage_text(raw_content, content_type):
    """
    Decode and extract readable text from a webpage response.
    """

    content_type = str(content_type or "").lower()

    if "charset=" in content_type:

        charset_match = re.search(
            r"charset\s*=\s*[\"']?([^;\s\"']+)",
            content_type
        )

        charset = (
            charset_match.group(1)
            if charset_match
            else "utf-8"
        )

    else:
        charset = "utf-8"

    try:

        decoded_content = raw_content.decode(
            charset,
            errors="replace"
        )

    except LookupError:

        decoded_content = raw_content.decode(
            "utf-8",
            errors="replace"
        )

    if "text/plain" in content_type:

        extracted_text = decoded_content.strip()

    else:

        extracted_text = trafilatura.extract(
            decoded_content,
            include_comments=False,
            include_tables=True,
            include_links=False,
            output_format="txt"
        )

        if not extracted_text:

            parser = VisibleTextParser()

            parser.feed(decoded_content)
            parser.close()

            extracted_text = parser.get_text()

    if not extracted_text:
        raise ValueError(
            "Could not extract readable webpage content."
        )

    extracted_text = re.sub(
        r"\n{3,}",
        "\n\n",
        extracted_text
    ).strip()

    return extracted_text


def read_webpage_content(url):
    """
    Safely retrieve and extract the actual contents of a webpage.

    Search snippets are never treated as webpage evidence.
    """

    validate_public_url(url)

    opener = urllib.request.build_opener(
        SafeRedirectHandler()
    )

    page_request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,"
                "text/plain;q=0.9,*/*;q=0.1"
            ),
            "Accept-Encoding": "identity",
            "Accept-Language": "en-US,en;q=0.9"
        }
    )

    try:

        with opener.open(
            page_request,
            timeout=WEB_REQUEST_TIMEOUT
        ) as response:

            final_url = response.geturl()

            validate_public_url(final_url)

            content_type = response.headers.get(
                "Content-Type",
                ""
            ).lower()

            if not any(
                item in content_type
                for item in SUPPORTED_CONTENT_TYPES
            ):
                raise ValueError(
                    "URL does not contain a supported "
                    "readable webpage."
                )

            raw_content = response.read(
                MAX_PAGE_SIZE + 1
            )

    except urllib.error.HTTPError as error:

        raise ValueError(
            f"Webpage request failed: HTTP {error.code} "
            f"{error.reason}"
        ) from error

    except urllib.error.URLError as error:

        raise ValueError(
            f"Could not access webpage: {error.reason}"
        ) from error

    if len(raw_content) > MAX_PAGE_SIZE:
        raise ValueError(
            "Webpage exceeds the configured reading limit."
        )

    extracted_text = extract_webpage_text(
        raw_content,
        content_type
    )

    title = ""

    try:

        metadata = trafilatura.extract_metadata(
            raw_content.decode(
                "utf-8",
                errors="replace"
            )
        )

        if metadata and metadata.title:
            title = metadata.title.strip()

    except Exception:
        pass

    return {
        "title": title,
        "url": final_url,
        "content": extracted_text,
        "content_type": content_type,
        "characters": len(extracted_text)
    }


# ============================================================
# SEARCH RESULT NORMALIZATION
# ============================================================

def normalize_search_url(url):
    """
    Normalize a search-result URL for validation
    and deduplication.
    """

    if not isinstance(url, str) or not url.strip():
        return ""

    url = url.strip()

    parsed = urllib.parse.urlsplit(url)

    if parsed.scheme.lower() not in ("http", "https"):
        return ""

    if not parsed.hostname:
        return ""

    if parsed.username or parsed.password:
        return ""

    try:
        port = parsed.port
    except ValueError:
        return ""

    hostname = parsed.hostname.lower()

    if ":" in hostname:
        hostname = f"[{hostname}]"

    netloc = hostname

    if port and not (
        parsed.scheme.lower() == "http" and port == 80
    ) and not (
        parsed.scheme.lower() == "https" and port == 443
    ):
        netloc += f":{port}"

    path = parsed.path or "/"

    return urllib.parse.urlunsplit((
        parsed.scheme.lower(),
        netloc,
        path,
        parsed.query,
        ""
    ))


def _search_result_limit(max_results):
    """
    Apply the configured maximum to SearXNG results.
    """

    try:
        requested = int(max_results)
    except (TypeError, ValueError):
        requested = MAX_WEB_SEARCH_RESULTS

    return max(
        1,
        min(requested, MAX_WEB_SEARCH_RESULTS)
    )


def _normalize_search_results(items, max_results):
    """
    Normalize, validate and deduplicate SearXNG results.

    Search snippets remain discovery information only.
    Actual pages must be retrieved separately.
    """

    normalized = []
    seen_urls = set()

    for item in items:

        if not isinstance(item, dict):
            continue

        raw_url = (
            item.get("url")
            or item.get("href")
            or ""
        )

        result_url = normalize_search_url(
            str(raw_url)
        )

        if not result_url:
            continue

        if result_url in seen_urls:
            continue

        try:

            validate_public_url(result_url)

        except (ValueError, OSError):
            continue

        seen_urls.add(result_url)

        title = str(
            item.get("title") or ""
        ).strip()

        snippet = str(
            item.get("snippet")
            or item.get("content")
            or item.get("body")
            or ""
        ).strip()

        normalized.append({
            "title": title,
            "url": result_url,
            "snippet": snippet
        })

        if len(normalized) >= max_results:
            break

    return normalized


# ============================================================
# SEARXNG SEARCH URL
# ============================================================

def _build_searxng_search_url(query):
    """
    Build the SearXNG JSON search endpoint.

    SEARXNG_URL is the configured server base URL.
    It may also include a path ending in /search.
    """

    base_url = str(
        SEARXNG_URL or ""
    ).strip()

    if not base_url:
        raise SearXNGError(
            "SearXNG endpoint is not configured."
        )

    parsed = urllib.parse.urlsplit(base_url)

    if parsed.scheme.lower() not in ("http", "https"):
        raise SearXNGError(
            "SearXNG endpoint must use HTTP or HTTPS."
        )

    if not parsed.hostname:
        raise SearXNGError(
            "SearXNG endpoint has no valid hostname."
        )

    if parsed.username or parsed.password:
        raise SearXNGError(
            "SearXNG endpoint must not contain credentials."
        )

    try:
        parsed.port
    except ValueError as error:
        raise SearXNGError(
            "SearXNG endpoint has an invalid port."
        ) from error

    path = parsed.path.rstrip("/")

    if not path.endswith("/search"):
        path += "/search"

    endpoint = urllib.parse.urlunsplit((
        parsed.scheme,
        parsed.netloc,
        path,
        "",
        ""
    ))

    parameters = urllib.parse.urlencode({
        "q": query,
        "format": "json"
    })

    return f"{endpoint}?{parameters}"


# ============================================================
# INDEPENDENT INTERNET SEARCH — SEARXNG ONLY
# ============================================================

def search_searxng(query, max_results=None):
    """
    Search the independent web through SearXNG.

    Returns:
        A list of normalized results with title, url and snippet.

    Returns an empty list when the search succeeds but produces
    no usable public webpage results.

    Raises SearXNGError when the provider is unavailable,
    misconfigured, returns an unsuccessful response,
    or produces invalid data.

    HTTP status codes are preserved for the research layer.

    Search snippets are discovery information only.
    Actual webpage content must be retrieved before
    treating it as evidence.
    """

    query = str(query).strip()[
        :MAX_SEARCH_QUERY_CHARS
    ]

    if not query:
        return []

    result_limit = _search_result_limit(
        max_results or MAX_WEB_SEARCH_RESULTS
    )

    search_url = _build_searxng_search_url(query)

    search_request = urllib.request.Request(
        search_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json"
        }
    )

    try:

        with urllib.request.urlopen(
            search_request,
            timeout=SEARXNG_TIMEOUT
        ) as response:

            status = getattr(
                response,
                "status",
                200
            )

            if status != 200:
                raise SearXNGError(
                    f"SearXNG returned HTTP {status}.",
                    status_code=status
                )

            raw_content = response.read(
                MAX_SEARXNG_RESPONSE_SIZE + 1
            )

    except urllib.error.HTTPError as error:

        raise SearXNGError(
            f"SearXNG request failed: HTTP {error.code} "
            f"{error.reason}",
            status_code=error.code
        ) from error

    except urllib.error.URLError as error:

        raise SearXNGError(
            f"SearXNG connection failed: {error.reason}"
        ) from error

    except TimeoutError as error:

        raise SearXNGError(
            "SearXNG request timed out."
        ) from error

    except OSError as error:

        raise SearXNGError(
            f"SearXNG network error: {error}"
        ) from error

    if len(raw_content) > MAX_SEARXNG_RESPONSE_SIZE:
        raise SearXNGError(
            "SearXNG response exceeded the 2 MB limit."
        )

    try:

        payload = json.loads(
            raw_content.decode("utf-8")
        )

    except (UnicodeDecodeError, json.JSONDecodeError) as error:

        raise SearXNGError(
            "SearXNG returned invalid JSON."
        ) from error

    if not isinstance(payload, dict):
        raise SearXNGError(
            "SearXNG returned an unexpected response structure."
        )

    search_results = payload.get("results")

    if not isinstance(search_results, list):
        raise SearXNGError(
            "SearXNG response does not contain a valid results list."
        )

    return _normalize_search_results(
        search_results,
        result_limit
    )
