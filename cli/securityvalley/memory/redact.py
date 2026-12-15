"""Strip credentials before anything leaves the machine.

Geniffy removes secrets from conversations, but files are kept exactly as sent, and a
proof of concept is precisely the kind of text that carries a live token.
"""

import re


REDACTED = "[redacted]"

# Anything that can carry a credential. A name missing from this list is a name whose value
# would be saved to a proof and kept, so err on the side of adding one.
SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "api-key",
        "apikey",
        "x-api-key",
        "x-apikey",
        "x-auth-token",
        "x-access-token",
        "x-session-token",
        "x-csrf-token",
        "x-xsrf-token",
        "x-amz-security-token",
    }
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
            re.DOTALL,
        ),
        REDACTED,
    ),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]+\.[\w-]*"), REDACTED),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\b(?:gnf_live_|sk-|gh[pousr]_|github_pat_|xox[abprs]-)[\w-]{8,}"), REDACTED),
    (
        re.compile(
            r"(?im)^(\s*(?:authorization|cookie|set-cookie|x-api-key|x-auth-token)\s*:\s*).+$"
        ),
        rf"\1{REDACTED}",
    ),
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}"), rf"\1 {REDACTED}"),
    (
        re.compile(
            r"(?i)([\"']?\b(?:password|passwd|pwd|secret|api_?key|access_?token|refresh_?token)\b"
            r"[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,;}]{3,}"
        ),
        rf"\1{REDACTED}",
    ),
    (
        # Session and token values in cookies, query strings and prose.
        re.compile(
            r"(?i)(\b(?:session(?:_?id)?|sessid|sid|phpsessid|jsessionid|connect\.sid|token|"
            r"auth_?token|id_?token|jwt|csrf_?token|xsrf_?token)\b[\"']?\s*[=:]\s*[\"']?)"
            r"[^\s\"'&,;}]{3,}"
        ),
        rf"\1{REDACTED}",
    ),
]


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
