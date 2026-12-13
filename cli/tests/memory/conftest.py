import importlib.util
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from geniffy import NotFoundError

from securityvalley.memory import Asset, AssetMemory, set_memory_session


class FakeGeniffy:
    """The part of the Geniffy SDK the store uses, kept in a dict per space."""

    def __init__(self, spaces: dict[str, dict[str, Any]] | None = None, name: str | None = None):
        self._spaces = {} if spaces is None else spaces
        self._name = name
        self.files = self.memories = self.sources = self

    @property
    def data(self) -> dict[str, Any]:
        assert self._name, "memory was used without naming a space"
        return self._spaces.setdefault(self._name, {"files": {}, "notes": []})

    def space(self, name: str) -> "FakeGeniffy":
        return FakeGeniffy(self._spaces, name)

    def forget_space(self, name: str) -> None:
        self._spaces.pop(name, None)

    def put(self, path: str, text: str, **_: Any) -> None:
        self.data["files"][path] = text

    def get(self, path: str) -> Any:
        if path not in self.data["files"]:
            raise NotFoundError("No such file", status=404)
        return SimpleNamespace(text=self.data["files"][path])

    def delete(self, path: str) -> None:
        self.data["files"].pop(path, None)

    def delete_prefix(self, prefix: str) -> int:
        gone = [p for p in self.data["files"] if p.startswith(prefix)]
        for path in gone:
            del self.data["files"][path]
        return len(gone)

    def list(self, prefix: str = "/", *, cursor: int = 0) -> Any:
        paths = sorted(p for p in self.data["files"] if p.startswith(prefix))
        page = [SimpleNamespace(path=p) for p in paths[cursor : cursor + 2]]
        more = cursor + 2 if cursor + 2 < len(paths) else None
        return SimpleNamespace(files=page, next=more)

    def add(self, text: str, *, labels: Any = None, **_: Any) -> Any:
        note = SimpleNamespace(
            id=len(self.data["notes"]) + 1, text=text, labels=labels, said_at="2026-12-12"
        )
        self.data["notes"].append(note)
        return note

    def briefing(self, *, cue: str) -> str:
        assert cue
        return "\n".join(note.text for note in self.data["notes"])


@pytest.fixture
def geniffy() -> FakeGeniffy:
    return FakeGeniffy()


@pytest.fixture(autouse=True)
def _no_session() -> Iterator[None]:
    yield
    set_memory_session(None)


@pytest.fixture
def remember(geniffy: FakeGeniffy) -> Callable[..., AssetMemory]:
    """Open the same asset's memory, as a new session would."""

    def open_memory(base_url: str = "http://shop.test", run: str = "run-1") -> AssetMemory:
        asset = Asset("shop.test", "web_application", "sv_test_shop", base_url)
        return AssetMemory(asset, client=geniffy, run=run)

    return open_memory


@pytest.fixture
def shop() -> Iterator[Callable[[int], str]]:
    path = Path(__file__).parents[3] / "demo" / "shop.py"
    spec = importlib.util.spec_from_file_location("demo_shop", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    servers = []

    def start(release: int) -> str:
        server = module.make_server(0, release)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()
