
"""
POWERGAME AI — REQUEST MODE SERVICE

Recognizes explicit user instructions concerning pretrained
knowledge and live research.

Authorization is evaluated independently for each request.
It is never stored as a permanent conversation setting.
"""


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
