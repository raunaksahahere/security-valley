"""One asset's memory in Geniffy. Every Geniffy call the CLI makes goes through here."""

import functools
import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, ParamSpec, TypeVar

from geniffy import Geniffy, GeniffyError, Memory, NotFoundError

from .assets import Asset
from .models import DeadEnd, Decision, Event, Finding, FindingStatus, next_status, now
from .redact import redact


logger = logging.getLogger(__name__)

P = ParamSpec("P")
T = TypeVar("T")
R = TypeVar("R", Finding, DeadEnd, Decision)

FINDINGS = "/findings/"
DEAD_ENDS = "/dead-ends/"
DECISIONS = "/decisions/"


class MemoryUnavailableError(Exception):
    """Geniffy could not be used. The message is safe to show and names the request id."""


def _guarded(func: Callable[P, T]) -> Callable[P, T]:
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return func(*args, **kwargs)
        except GeniffyError as e:
            logger.warning("Geniffy %s failed: %s", func.__name__, e)
            raise MemoryUnavailableError(str(e)) from e

    return wrapper


def _plain(memories: list[Memory]) -> list[dict[str, Any]]:
    return [{"id": m.id, "text": m.text, "said_at": m.said_at} for m in memories]


@functools.lru_cache(maxsize=1)
def _shared_client() -> Geniffy:
    return Geniffy()


# A signed-in CLI sets this to reach Geniffy through the Security Valley API (remote.py).
_client_override: Any = None


def set_client(client: Any) -> None:
    global _client_override  # noqa: PLW0603
    _client_override = client


def get_client() -> Any:
    if _client_override is not None:
        return _client_override
    if not os.getenv("GENIFFY_API_KEY"):
        raise MemoryUnavailableError(
            "GENIFFY_API_KEY is not set. Create a key at https://geniffy.com/app/keys and "
            "export it in this terminal."
        )
    return _shared_client()


class AssetMemory:
    def __init__(self, asset: Asset, client: Any | None = None, run: str = "") -> None:
        self.asset = asset
        self.run = run
        self._client = client or get_client()
        # Only the bound client is used for memory. The unbound one would write to the
        # account owner's own memory, where every asset would mix.
        self._mem = self._client.space(asset.space)
        register = getattr(self._client, "register", None)
        if register is not None:
            _guarded(register)(asset, run)

    def _labels(self, kind: str) -> dict[str, str]:
        return {"project": self.asset.space, "kind": kind}

    # Recall

    @_guarded
    def briefing(self, cue: str) -> str:
        return str(self._mem.briefing(cue=cue))

    @_guarded
    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        return _plain(self._mem.search(query, limit=limit))

    @_guarded
    def ask(self, question: str) -> dict[str, Any]:
        answer = self._mem.ask(question)
        # Geniffy can run out of time writing the answer, so its evidence is returned too.
        return {
            "answer": str(answer),
            "memories": _plain(answer.memories),
        }

    # Exact records

    def _put(self, prefix: str, record: Finding | DeadEnd | Decision, kind: str) -> None:
        self._mem.files.put(f"{prefix}{record.id}.md", record.to_text(), labels=self._labels(kind))

    def _read(self, path: str, model: type[R]) -> R | None:
        try:
            return model.from_text(self._mem.files.get(path).text)
        except NotFoundError:
            return None
        except ValueError:
            logger.warning("Skipping unreadable memory record %s", path)
            return None

    def _read_all(self, prefix: str, model: type[R]) -> list[R]:
        paths: list[str] = []
        cursor: int | None = 0
        while cursor is not None:
            page = self._mem.files.list(prefix, cursor=cursor)
            paths += [f.path for f in page.files]
            cursor = page.next
        if not paths:
            return []
        with ThreadPoolExecutor(max_workers=8) as pool:
            records = pool.map(lambda path: self._read(path, model), paths)
            return [record for record in records if record is not None]

    @_guarded
    def findings(self) -> list[Finding]:
        return self._read_all(FINDINGS, Finding)

    @_guarded
    def finding(self, finding_id: str) -> Finding | None:
        if not finding_id.isalnum():
            return None
        return self._read(f"{FINDINGS}{finding_id}.md", Finding)

    @_guarded
    def dead_ends(self) -> list[DeadEnd]:
        return self._read_all(DEAD_ENDS, DeadEnd)

    @_guarded
    def save_finding(self, finding: Finding) -> Finding:
        """Save a confirmed finding. Seeing a known one again extends its history."""
        known = self._read(f"{FINDINGS}{finding.id}.md", Finding)
        if known is None:
            finding.history = [Event(status=finding.status, run=self.run, note="First confirmed")]
            self._put(FINDINGS, finding, "finding")
            return finding

        known.severity = finding.severity
        known.details = finding.details or known.details
        known.impact = finding.impact or known.impact
        known.remediation = finding.remediation or known.remediation
        known.cvss = finding.cvss or known.cvss
        known.check = finding.check or known.check
        # A person's "accepted risk" or "false positive" outlives the agent finding it again.
        if known.status in ("open", "fixed", "regressed"):
            after = next_status(known.status, still_vulnerable=True)
            known.move_to(after, self.run, "Confirmed again")
        self._put(FINDINGS, known, "finding")
        return known

    @_guarded
    def set_status(self, finding: Finding, status: FindingStatus, note: str = "") -> Finding:
        finding.move_to(status, self.run, note)
        self._put(FINDINGS, finding, "finding")
        return finding

    @_guarded
    def save_dead_end(self, dead_end: DeadEnd) -> DeadEnd:
        dead_end.run = self.run
        self._put(DEAD_ENDS, dead_end, "dead-end")
        return dead_end

    @_guarded
    def decisions(self) -> list[Decision]:
        return self._read_all(DECISIONS, Decision)

    @_guarded
    def decide(self, text: str) -> Decision:
        """Save what a person told us. It is kept exactly, since learning can find no fact in it."""
        decision = Decision(text=text)
        self._put(DECISIONS, decision, "decision")
        return decision

    @_guarded
    def correct_decision(self, decision_id: str, text: str) -> Decision | None:
        if not decision_id.isalnum():
            return None
        decision = self._read(f"{DECISIONS}{decision_id}.md", Decision)
        if decision is None:
            return None
        decision.replaces.append(decision.text)
        decision.text, decision.at = text, now()
        self._put(DECISIONS, decision, "decision")
        return decision

    # Learned memories

    @_guarded
    def save_handoff(self, summary: str) -> str:
        source = self._mem.memories.add(
            f"Security assessment {self.run} of {self.asset.identity} finished.\n\n"
            f"{redact(summary)}",
            title=f"Assessment handoff {self.run}",
            external_id=f"handoff:{self.run}",
            labels=self._labels("handoff"),
        )
        return str(source.id)

    @_guarded
    def correct(self, memory_id: int, text: str) -> None:
        self._mem.memories.correct(memory_id, redact(text))

    @_guarded
    def export(self) -> dict[str, Any]:
        return dict(self._mem.export())

    @_guarded
    def forget(self) -> None:
        self._client.forget_space(self.asset.space)
