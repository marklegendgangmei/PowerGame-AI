
import json
import re

from config import DEFAULT_MODEL
from services.ollama_service import (
    ask_ollama,
    get_installed_models,
)


INTENTS = {
    "CONVERSATIONAL",
    "CONTENT_TRANSFORMATION",
    "CREATIVE_GENERATION",
    "CONTEXTUAL_RESPONSE",
    "CLARIFICATION_REQUIRED",
    "FACTUAL_RESEARCH",
}


STANDALONE_GREETINGS = {
    "hi",
    "hello",
    "hey",
    "hi there",
    "hello there",
    "hey there",
    "good morning",
    "good afternoon",
    "good evening",
    "how are you",
    "how are you?",
}

# Current-status questions are unambiguously research requests.
# Route them directly instead of spending an additional Ollama call
# on intent classification.
CURRENT_FACTUAL_PATTERNS = (
    r"\bwho\s+is\s+the\b",
    r"\bwho(?:'s|\s+is)\s+(?:the\s+)?(?:president|prime minister|chief minister|governor|ceo)\b",
    r"\b(current|currently|today|latest|recent|now|this week|this month|as of|incumbent|officeholder)\b",
    r"\bwhat\s+is\s+the\s+current\b",
    r"\bwhat(?:'s|\s+is)\s+happening\s+(?:today|now)\b",
)


def _is_current_factual_request(message):
    normalized = _normalise_message(message)
    return any(
        re.search(pattern, normalized, flags=re.IGNORECASE)
        for pattern in CURRENT_FACTUAL_PATTERNS
    )


def _normalise_message(message):
    text = str(message or "").strip().lower()
    text = re.sub(r"\s+", " ", text)
    return text


def _conversation_result(intent, method):
    return {
        "intent": intent,
        "route": (
            "RESEARCH"
            if intent == "FACTUAL_RESEARCH"
            else "CONVERSATION"
        ),
        "method": method,
    }


def _safe_history(recent_history):
    if not isinstance(recent_history, list):
        return []

    cleaned = []

    for item in recent_history[-4:]:
        if not isinstance(item, dict):
            continue

        role = str(item.get("role") or "").strip().lower()

        if role not in ("user", "assistant"):
            continue

        content = str(item.get("content") or "").strip()

        if not content:
            continue

        cleaned.append({
            "role": role,
            "content": content[:2000],
        })

    return cleaned


def _build_classifier_prompt(latest_message, recent_history):
    history_text = json.dumps(
        recent_history,
        ensure_ascii=False,
        indent=2,
    )

    return f"""
You are the intent classifier for POWERGAME AI.

Your task is to classify ONLY the latest user message.
Use the recent conversation history to understand its meaning
and references.

RECENT CONVERSATION HISTORY:
{history_text}

LATEST USER MESSAGE:
{latest_message}

Choose exactly ONE of these six intent labels:

1. CONVERSATIONAL
   Greetings, ordinary conversation, casual exchanges,
   non-research discussion, and conversational responses.

2. CONTENT_TRANSFORMATION
   Rewriting, editing, correcting grammar, summarising,
   translating, restructuring, polishing, or transforming
   material supplied by the user.

3. CREATIVE_GENERATION
   Creating original scripts, stories, speeches, captions,
   ideas, fictional content, or other creative material.

4. CONTEXTUAL_RESPONSE
   A follow-up that can be answered using the established
   conversation context or material already supplied, without
   requiring new external factual research.

5. CLARIFICATION_REQUIRED
   The request is ambiguous, incomplete, contradictory, or
   lacks an essential reference needed to understand what
   the user is asking.

6. FACTUAL_RESEARCH
   The user is asking for factual information that requires
   checking external sources, current information, verification,
   research, or evidence not already available in the
   conversation.

CLASSIFICATION RULES:

- Classify the latest message, not the entire conversation.
- Use history to resolve references such as "that", "he",
  "the previous point", and "continue".
- Do not classify a rewriting or editing request as research
  merely because the supplied material contains factual claims.
- Do not classify a creative-writing request as research
  merely because it concerns a real-world subject.
- A request for current information, verification, sources,
  or new factual evidence is FACTUAL_RESEARCH.
- If the latest message is a follow-up that can be answered
  from the existing conversation, use CONTEXTUAL_RESPONSE.
- If the intended task cannot be determined, use
  CLARIFICATION_REQUIRED.
- Do not answer the user's message.
- Do not explain your decision.
- Do not produce additional labels.

OUTPUT FORMAT:

Return only one valid JSON object:

{{
  "intent": "ONE_OF_THE_SIX_LABELS"
}}
"""


def _extract_intent(response):
    if not isinstance(response, str):
        return None

    text = response.strip()

    if not text:
        return None

    # Remove optional Markdown code fences.
    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\s*```$",
        "",
        text,
    ).strip()

    # First attempt: parse the complete response.
    try:
        parsed = json.loads(text)

        if isinstance(parsed, dict):
            intent = str(
                parsed.get("intent") or ""
            ).strip().upper()

            if intent in INTENTS:
                return intent

    except (json.JSONDecodeError, TypeError):
        pass

    # Second attempt: locate a JSON object inside extra text.
    match = re.search(
        r"\{.*?\}",
        text,
        flags=re.DOTALL,
    )

    if match:
        try:
            parsed = json.loads(match.group(0))

            if isinstance(parsed, dict):
                intent = str(
                    parsed.get("intent") or ""
                ).strip().upper()

                if intent in INTENTS:
                    return intent

        except (json.JSONDecodeError, TypeError):
            pass

    # Accept an exact standalone label only.
    standalone = text.strip().upper()

    if standalone in INTENTS:
        return standalone

    return None


def classify_intent(
    latest_message,
    recent_history=None,
    request_id=None,
):
    """
    Classify the latest user message.

    Returns:
        {
            "intent": "...",
            "route": "CONVERSATION" or "RESEARCH",
            "method": "DETERMINISTIC", "LLM", or "FAIL_SAFE"
        }

    Only FACTUAL_RESEARCH is routed to external research.

    Any classifier failure, missing model, invalid response,
    or unexpected error defaults to CLARIFICATION_REQUIRED.
    """

    message = str(latest_message or "").strip()

    if not message:
        return _conversation_result(
            "CLARIFICATION_REQUIRED",
            "FAIL_SAFE",
        )

    # Deterministic fast path for standalone greetings.
    normalized = _normalise_message(message)

    if normalized in STANDALONE_GREETINGS:
        return _conversation_result(
            "CONVERSATIONAL",
            "DETERMINISTIC",
        )

    if _is_current_factual_request(message):
        return _conversation_result(
            "FACTUAL_RESEARCH",
            "DETERMINISTIC_CURRENT_FACT",
        )

    history = _safe_history(recent_history)

    try:
        installed_models = get_installed_models()

        if not installed_models:
            return _conversation_result(
                "CLARIFICATION_REQUIRED",
                "FAIL_SAFE",
            )

        if DEFAULT_MODEL not in installed_models:
            return _conversation_result(
                "CLARIFICATION_REQUIRED",
                "FAIL_SAFE",
            )

        prompt = _build_classifier_prompt(
            message,
            history,
        )

        classifier_messages = [
            {
                "role": "system",
                "content": (
                    "You are a strict intent-classification "
                    "component. Return only the requested JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ]

        response = ask_ollama(
            classifier_messages,
            DEFAULT_MODEL,
            request_id=request_id,
        )

        intent = _extract_intent(response)

        if intent not in INTENTS:
            return _conversation_result(
                "CLARIFICATION_REQUIRED",
                "FAIL_SAFE",
            )

        return _conversation_result(
            intent,
            "LLM",
        )

    except Exception:
        # A classifier failure must never accidentally
        # authorize external research.
        return _conversation_result(
            "CLARIFICATION_REQUIRED",
            "FAIL_SAFE",
        )
