"""One signed-in person's corner of Geniffy: their assets and what they did, for the website.

Each person gets a workspace named after their account, so the spaces of their assets can
never be reached from anyone else's. Their own account space keeps an index of those assets
and a short log of recent actions.
"""

import contextlib
import hashlib
import json
import re
import threading
from typing import Any

from geniffy import NotFoundError
from pydantic import BaseModel, Field

from .assets import Asset, asset_from_target, space_for
from .models import now
from .redact import redact
from .store import AssetMemory, _guarded, get_client


ACTIVITY = "/activity/log.json"
ASSETS = "/assets/"
KEEP_EVENTS = 200
_MAX_SUMMARY = 300
_SPACE = re.compile(r"[a-z0-9_-]{1,120}")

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

    def _mem_name(self) -> str:
        return f"sv_{self.workspace}_account"
