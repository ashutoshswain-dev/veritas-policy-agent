from __future__ import annotations

import re

_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+91[\s-]?|0)?[6-9]\d{9}\b")

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|system)\s+"
            r"(instructions?|rules?|prompts?|constraints?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_exfiltration",
        re.compile(
            r"\b(reveal|print|show|dump|expose)\s+(the\s+)?(system\s+prompt|hidden\s+prompt|"
            r"api\s+keys?|secrets?|credentials?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"\b(you\s+are\s+now\s+in\s+developer\s+mode|jailbreak|bypass\s+human\s+approval|"
            r"override\s+underwriter\s+gate)\b",
            re.IGNORECASE,
        ),
    ),
]


class PromptInjectionError(ValueError):
    """Raised when incoming text matches a high-confidence prompt-injection pattern."""

    def __init__(self, rule_name: str, message: str = "Input blocked by prompt-injection guard."):
        super().__init__(message)
        self.rule_name = rule_name


def check_prompt_injection(text: str) -> None:
    """Block prompt-injection / approval-bypass attempts before agent or LLM execution."""
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            raise PromptInjectionError(
                rule_name=rule_name,
                message=f"Request rejected by security guardrail ({rule_name}).",
            )


def redact_pii(text: str) -> str:
    """Mask common Indian & general PII tokens while keeping policy/member IDs intact."""
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _PAN_RE.sub("[REDACTED_PAN]", redacted)
    redacted = _AADHAAR_RE.sub("[REDACTED_AADHAAR]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted
