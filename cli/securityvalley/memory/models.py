"""Records kept in an asset's memory.

Each record is one Geniffy file: prose that Geniffy learns from, then a JSON block that
is read back exactly. Recall needs the first, replaying a proof needs the second.
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, model_validator

from . import cvss
from .redact import SENSITIVE_HEADERS, redact


FindingStatus = Literal["open", "fixed", "regressed", "accepted_risk", "false_positive"]

# The record is the last block and one line long. Details may hold JSON blocks of their own.
_RECORD_BLOCK = re.compile(r"```json\n([^\n]*)\n```\s*\Z")
_MAX_DETAILS = 4000


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def next_status(before: FindingStatus, *, still_vulnerable: bool) -> FindingStatus:
    """Where a re-test takes a finding. One that works again after a fix is a regression."""
    if not still_vulnerable:
        return "fixed"
    return "regressed" if before in ("fixed", "regressed") else "open"


def _record_id(*parts: str) -> str:
    key = "\0".join(" ".join(part.lower().split()) for part in parts)
    return hashlib.sha256(key.encode()).hexdigest()[:10]


def _redact_all(value: Any) -> Any:
    """Redact field by field: doing it on serialized JSON could cut through a quote."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {key: _redact_all(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_all(item) for item in value]
    return value


def _endpoint_key(endpoint: str) -> str:
    """`GET https://shop.test/search?q=1` and `GET /search` are the same place."""
    words = endpoint.split()
    method = words[0].upper() if len(words) > 1 else "GET"
    return f"{method} {urlsplit(words[-1]).path.rstrip('/') or '/'}" if words else ""


class ReplayCheck(BaseModel):
    """One HTTP request whose response proves the finding is present."""

    method: str = "GET"
    path: str
    headers: dict[str, str] = Field(default_factory=dict)
    body: str | None = None
    expect_status: int | None = None
    expect_contains: str | None = None
    expect_headers: dict[str, str] = Field(default_factory=dict)
    needs_auth: bool = False
    gone_means_fixed: bool = False

    @model_validator(mode="after")
    def _validate(self) -> Self:
        self.method = self.method.upper()
        parts = urlsplit(self.path)
        if parts.scheme or parts.netloc or not self.path.startswith("/"):
            raise ValueError("path must be relative to the target, such as /search?q=1")
        if self.expect_status is None and not self.expect_contains and not self.expect_headers:
            raise ValueError("a check needs expect_status, expect_contains or expect_headers")
        named = [name for name in self.expect_headers if name.lower() in SENSITIVE_HEADERS]
        if named:
            # A proof is kept for as long as the asset lives, so it may never hold a
            # credential. Refusing is better than redacting: a redacted value would never
            # match again, which hides a broken proof instead of showing one.
            raise ValueError(
                f"expect_headers may not hold {', '.join(sorted(named))}: a saved proof would "
                "keep the value. Expect a status or body text instead."
            )
        self.expect_headers = {name.lower(): value for name, value in self.expect_headers.items()}
        if "access-control-allow-origin" in self.expect_headers and not any(
            name.lower() == "origin" for name in self.headers
        ):
            raise ValueError("a CORS proof must send the Origin it expects back: put it in headers")
        sensitive = [name for name in self.headers if name.lower() in SENSITIVE_HEADERS]
        if sensitive:
            self.needs_auth = True
            self.headers = {k: v for k, v in self.headers.items() if k not in sensitive}
        return self


class Event(BaseModel):
    at: str = Field(default_factory=now)
    status: FindingStatus
    run: str = ""
    note: str = ""


class _Record(BaseModel):
    id: str = ""

    def prose(self) -> str:
        raise NotImplementedError

    def to_text(self) -> str:
        record = json.dumps(_redact_all(self.model_dump()), ensure_ascii=False)
        return f"{redact(self.prose())}\n\n```json\n{record}\n```\n"

    @classmethod
    def from_text(cls, text: str) -> Self:
        block = _RECORD_BLOCK.search(text)
        if block is None:
            raise ValueError("no record block")
        return cls.model_validate(json.loads(block.group(1)))


class Finding(_Record):
    title: str
    severity: str
    details: str = ""
    impact: str = ""
    remediation: str = ""
    cvss: str = ""
    endpoint: str = ""
    category: str = ""
    status: FindingStatus = "open"
    check: ReplayCheck | None = None
    history: list[Event] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fill(self) -> Self:
        self.details = self.details[:_MAX_DETAILS]
        self.impact = self.impact[:_MAX_DETAILS]
        self.remediation = self.remediation[:_MAX_DETAILS]
        if self.cvss:
            self.cvss = cvss.normalise(self.cvss)
        if not self.id:
            # Models word titles differently every run, so prefer what does not change.
            name = self.category or self.title
            self.id = _record_id(name, _endpoint_key(self.endpoint))
        if self.check and _redact_all(self.check.model_dump()) != self.check.model_dump():
            # A proof with its secret cut out would stop matching and look like a fix.
            self.check = None
        if not self.history:
            self.history = [Event(status=self.status)]
        return self

    def move_to(self, status: FindingStatus, run: str = "", note: str = "") -> None:
        self.status = status
        self.history.append(Event(status=status, run=run, note=note))

    def prose(self) -> str:
        where = f" at {self.endpoint}" if self.endpoint else ""
        latest = self.history[-1]
        lines = [
            f"# Security finding {self.id}: {self.title}",
            f"The {self.severity} severity finding '{self.title}'{where} "
            f"is {self.status.replace('_', ' ')} as of {latest.at[:10]}.",
            f"It was first recorded on {self.history[0].at[:10]}.",
        ]
        if latest.note:
            lines.append(f"Latest evidence: {latest.note}")
        if self.details:
            lines += ["", self.details]
        if self.impact:
            lines += ["", f"Impact: {self.impact}"]
        if self.remediation:
            lines += ["", f"Fix: {self.remediation}"]
        return "\n".join(lines)


class DeadEnd(_Record):
    area: str
    attempted: str
    reason: str
    retry_when: str = ""
    run: str = ""
    at: str = Field(default_factory=now)

    @model_validator(mode="after")
    def _fill(self) -> Self:
        if not self.id:
            self.id = _record_id(self.area, self.attempted)
        return self

    def prose(self) -> str:
        lines = [
            f"# Dead end {self.id}: {self.area}",
            f"On {self.at[:10]} we tried {self.attempted} against {self.area}. "
            f"It did not work because {self.reason}.",
        ]
        if self.retry_when:
            lines.append(f"Only worth trying again when {self.retry_when}.")
        return "\n".join(lines)


class Decision(_Record):
    text: str
    at: str = Field(default_factory=now)
    replaces: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fill(self) -> Self:
        if not self.id:
            # The prefix tells a decision from a learned memory, whose id is a number.
            self.id = f"d{_record_id(self.text)}"
        return self

    def prose(self) -> str:
        return f"# Team decision {self.id}\nOn {self.at[:10]} the team decided: {self.text}"
