"""One signed-in person's corner of Geniffy: their assets and what they did, for the website.

Each person gets a workspace named after their account, so the spaces of their assets can
never be reached from anyone else's. Their own account space keeps an index of those assets,
a short log of recent actions, and every report they downloaded.

Reports are kept here rather than in the asset's space, where Geniffy would learn each copy
again and an agent's briefing would fill up with old reports. A CLI can never write here.
"""

import contextlib
import hashlib
import json
import re
import threading
from typing import Any, Literal

from geniffy import NotFoundError
from pydantic import BaseModel, Field

from .assets import Asset, asset_from_target, space_for
from .models import now
from .redact import redact
from .report import sealed
from .store import AssetMemory, _guarded, get_client


ACTIVITY = "/activity/log.json"
ASSETS = "/assets/"
REPORTS = "/reports/"
KEEP_EVENTS = 200
KEEP_REPORTS = 50
SAMPLE = "sample"
_MAX_SUMMARY = 300
_SPACE = re.compile(r"[a-z0-9_-]{1,120}")
_REPORT_ID = re.compile(r"[0-9a-f]{16}")

ReportFormat = Literal["pdf", "markdown", "json"]

# One process serves the website, so a lock per person keeps the log's read and write together.
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def workspace_for(user_id: str) -> str:
    """A stable, opaque workspace name for one account."""
    return "u" + hashlib.sha256(user_id.encode()).hexdigest()[:16]


class Event(BaseModel):
    at: str = Field(default_factory=now)
    action: str
    asset: str = ""
    summary: str = ""


class AssetEntry(BaseModel):
    identity: str
    kind: str
    space: str
    base_url: str | None = None
    first_seen: str = Field(default_factory=now)
    last_used: str = Field(default_factory=now)


class IssuedReport(BaseModel):
    """One version of an asset's report, as someone downloaded it."""

    report_id: str
    document_id: str
    content_sha256: str
    generated_at: str
    last_downloaded: str = Field(default_factory=now)
    downloads: int = 0
    formats: list[str] = Field(default_factory=list)
    client: str = ""
    prepared_by: str = ""
    reviewed_by: str = ""
    overall_risk: str = ""
    findings: int = 0
    unresolved: int = 0

    @classmethod
    def of(cls, report: dict[str, Any]) -> "IssuedReport":
        summary, engagement = report["summary"], report.get("engagement") or {}
        totals = summary.get("totals") or {}
        return cls(
            report_id=report["report_id"],
            document_id=report["document_id"],
            content_sha256=report["content_sha256"],
            generated_at=report["generated_at"],
            client=engagement.get("client", ""),
            prepared_by=engagement.get("prepared_by", ""),
            reviewed_by=engagement.get("reviewed_by", ""),
            overall_risk=summary.get("overall_risk", ""),
            findings=len(report["findings"]),
            unresolved=totals.get("open", 0) + totals.get("regressed", 0),
        )


class Account:
    def __init__(self, user_id: str, client: Any | None = None) -> None:
        self.workspace = workspace_for(user_id)
        self._client = client or get_client()
        self._mem = self._client.space(f"sv_{self.workspace}_account")
        with _locks_guard:
            self._lock = _locks.setdefault(self.workspace, threading.Lock())

    def asset(self, url: str) -> AssetMemory:
        """Open one of this person's web assets, and remember that they use it."""
        asset = asset_from_target("web_application", {"target_url": url}, self.workspace)
        self._index(asset)
        return AssetMemory(asset, client=self._client)

    def adopt(self, identity: str, kind: str, space: str, base_url: str | None) -> bool:
        """Index an asset a signed-in CLI named, if its space really is this person's."""
        if space != space_for(self.workspace, identity) or space == self._mem_name():
            return False
        self._index(Asset(identity, kind, space, base_url))
        return True

    def can_use(self, space: str) -> bool:
        """Whether a CLI may touch a space: one of this person's assets, never the account."""
        return (
            space.startswith(f"sv_{self.workspace}_")
            and bool(_SPACE.fullmatch(space))
            and space != self._mem_name()
        )

    def owned(self, space: str) -> AssetMemory | None:
        """Open an asset by its space, only if it is one of this person's."""
        entry = self._entry(space)
        if entry is None:
            return None
        asset = Asset(entry.identity, entry.kind, entry.space, entry.base_url)
        return AssetMemory(asset, client=self._client)

    # Asset index

    def _entry(self, space: str) -> AssetEntry | None:
        if not space.startswith(f"sv_{self.workspace}_") or not _SPACE.fullmatch(space):
            return None
        try:
            return AssetEntry.model_validate_json(self._mem.files.get(f"{ASSETS}{space}").text)
        except (NotFoundError, ValueError):
            return None

    @_guarded
    def _index(self, asset: Asset) -> None:
        entry = self._entry(asset.space)
        if entry is None:
            entry = AssetEntry(
                identity=asset.identity, kind=asset.kind, space=asset.space, base_url=asset.base_url
            )
        entry.last_used = now()
        self._mem.files.put(
            f"{ASSETS}{asset.space}",
            entry.model_dump_json(),
            labels={"project": self._mem_name(), "kind": "asset-index"},
        )

    @_guarded
    def assets(self) -> list[AssetEntry]:
        paths: list[str] = []
        cursor: int | None = 0
        while cursor is not None:
            page = self._mem.files.list(ASSETS, cursor=cursor)
            paths += [f.path for f in page.files]
            cursor = page.next
        entries = [self._entry(path.removeprefix(ASSETS)) for path in paths]
        found = [entry for entry in entries if entry is not None]
        return sorted(found, key=lambda entry: entry.last_used, reverse=True)

    @_guarded
    def drop(self, space: str) -> None:
        """Erase an asset's memory and take it out of the index."""
        if not self.can_use(space):
            return
        self._client.forget_space(space)
        self._mem.files.delete_prefix(f"{REPORTS}{space}/")
        with contextlib.suppress(NotFoundError):
            self._mem.files.delete(f"{ASSETS}{space}")

    # Activity

    def _events(self) -> list[Event]:
        try:
            raw = json.loads(self._mem.files.get(ACTIVITY).text)
        except (NotFoundError, ValueError):
            return []
        events = []
        for item in raw if isinstance(raw, list) else []:
            try:
                events.append(Event.model_validate(item))
            except ValueError:
                continue
        return events

    @_guarded
    def activity(self, limit: int = 50) -> list[Event]:
        return list(reversed(self._events()))[:limit]

    @_guarded
    def log(self, action: str, asset: str = "", summary: str = "") -> None:
        event = Event(action=action, asset=asset, summary=redact(summary)[:_MAX_SUMMARY])
        with self._lock:
            events = [*self._events(), event][-KEEP_EVENTS:]
            self._mem.files.put(
                ACTIVITY,
                json.dumps([e.model_dump() for e in events]),
                labels={"project": self._mem_name(), "kind": "activity"},
            )

    # Reports someone downloaded

    def _reports_folder(self, space: str) -> str | None:
        """Where an asset's reports are kept: only this person's own assets, or the sample."""
        if space == SAMPLE or self._entry(space) is not None:
            return f"{REPORTS}{space}/"
        return None

    def _issued(self, folder: str) -> list[IssuedReport]:
        try:
            raw = json.loads(self._mem.files.get(f"{folder}index.json").text)
        except (NotFoundError, ValueError):
            return []
        issued = []
        for item in raw if isinstance(raw, list) else []:
            try:
                issued.append(IssuedReport.model_validate(item))
            except ValueError:
                continue
        return issued

    @_guarded
    def keep_report(
        self, space: str, report: dict[str, Any], file_format: ReportFormat
    ) -> IssuedReport | None:
        """Keep a downloaded report, so the same document can be had again later.

        The same records for the same client make the same report, which is kept once and
        counted again. Only the newest KEEP_REPORTS versions of an asset are kept.
        """
        folder = self._reports_folder(space)
        if folder is None or not sealed(report):
            return None
        labels = {"project": self._mem_name(), "kind": "report"}
        with self._lock:
            issued = self._issued(folder)
            entry = next((e for e in issued if e.report_id == report["report_id"]), None)
            if entry is None:
                self._mem.files.put(
                    f"{folder}{report['report_id']}.json", json.dumps(report), labels=labels
                )
                entry = IssuedReport.of(report)
                issued.append(entry)
            entry.downloads += 1
            entry.last_downloaded = now()
            if file_format not in entry.formats:
                entry.formats.append(file_format)
            issued.sort(key=lambda e: e.generated_at)
            for old in issued[:-KEEP_REPORTS]:
                with contextlib.suppress(NotFoundError):
                    self._mem.files.delete(f"{folder}{old.report_id}.json")
            self._mem.files.put(
                f"{folder}index.json",
                json.dumps([e.model_dump() for e in issued[-KEEP_REPORTS:]]),
                labels={**labels, "kind": "report-index"},
            )
        return entry

    @_guarded
    def reports(self, space: str) -> list[IssuedReport]:
        """An asset's downloaded reports, newest first."""
        folder = self._reports_folder(space)
        issued = self._issued(folder) if folder else []
        return sorted(issued, key=lambda e: e.generated_at, reverse=True)

    @_guarded
    def issued_report(self, space: str, report_id: str) -> dict[str, Any] | None:
        """A report exactly as it was downloaded, if it is kept and still matches its hash."""
        folder = self._reports_folder(space)
        if folder is None or not _REPORT_ID.fullmatch(report_id):
            return None
        try:
            kept = json.loads(self._mem.files.get(f"{folder}{report_id}.json").text)
        except (NotFoundError, ValueError):
            return None
        return kept if sealed(kept) and kept["report_id"] == report_id else None

    def _mem_name(self) -> str:
        return f"sv_{self.workspace}_account"
