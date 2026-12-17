"""Pre-Prompt Privacy Gateway redacting secrets and PII before external LLM calls."""

import re

# Ordered rules: DB connection strings MUST run before API_KEY and EMAIL so '@' and tokens inside URIs stay intact.
_REDACTION_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "DB_CONNECTION_STRING",
        re.compile(
            r"\b(?:postgres|postgresql|mongodb|mysql|redis)(?:\+[a-zA-Z0-9_]+)?://[^\s'\"`<>]+",
            re.IGNORECASE,
        ),
        "[REDACTED_SECRET]",
    ),
    (
        "API_KEY",
        re.compile(
            r"(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{10,})(?![A-Za-z0-9_-])"
        ),
        "[REDACTED_SECRET]",
    ),
    (
        "JWT_TOKEN",
        re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_=-]+\b"),
        "[REDACTED_SECRET]",
    ),
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "PHONE_NUMBER",
        re.compile(
            r"(?<![\w.])(?:"
            r"\+\d{1,3}[\s.\-]?(?:\(\d{2,4}\)[\s.\-]?)?(?:\d[\s.\-]?){8,12}\d"
            r"|(?:\(\d{3}\)|\d{3})[\s.\-]\d{3}[\s.\-]\d{4}"
            r"|\d{10}"
            r")(?!(?:\.\d)|\w)"
        ),
        "[REDACTED_PHONE]",
    ),
]


def sanitize_for_llm(text: str) -> tuple[str, list[str]]:
    """
    Redact DB connection strings, API keys, JWT tokens, email addresses, and phone numbers
    prior to any external LLM prompt invocation.

    Returns (sanitized_text, ordered_unique_redaction_types).
    """
    if not text:
        return "", []

    sanitized = text
    applied: list[str] = []
    for redaction_type, pattern, placeholder in _REDACTION_RULES:
        sanitized, count = pattern.subn(placeholder, sanitized)
        if count > 0 and redaction_type not in applied:
            applied.append(redaction_type)

    return sanitized, applied
