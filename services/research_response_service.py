
"""
POWERGAME AI — RESEARCH RESPONSE SERVICE

Normalizes research results and constructs deterministic
responses when research fails or produces inadequate evidence.
"""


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
