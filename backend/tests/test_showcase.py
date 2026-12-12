"""Run from the repository root: cli/.venv/bin/python -m pytest backend/tests --no-cov"""

import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT / "demo"), str(ROOT / "backend"), str(ROOT / "cli")]

from app import main  # noqa: E402
from tests.memory.conftest import FakeGeniffy  # noqa: E402


@pytest.fixture
def geniffy(monkeypatch: pytest.MonkeyPatch) -> FakeGeniffy:
    fake = FakeGeniffy()
    fake.spaces = lambda: [{"space": name} for name in fake._spaces]
    monkeypatch.setattr(main, "get_client", lambda: fake)
    monkeypatch.setattr("securityvalley.memory.store.get_client", lambda: fake)
    return fake


@pytest.fixture
def client(geniffy: FakeGeniffy) -> Iterator[TestClient]:
    with TestClient(main.app) as test_client:
        yield test_client


def start(client: TestClient) -> dict[str, str]:
    return {"X-Showcase-Session": client.post("/api/sessions").json()["session"]}


def assess(client: TestClient, headers: dict[str, str], release: int, memory: bool = True) -> dict:
    body = {"release": release, "use_memory": memory}
    return client.post("/api/assess", json=body, headers=headers).json()


def test_memory_finds_the_regression_with_fewer_requests(client: TestClient) -> None:
    visitor = start(client)
    first = assess(client, visitor, 1)
    assess(client, visitor, 2)
    third = assess(client, visitor, 3)
    without = assess(client, visitor, 3, memory=False)

    assert third["requests"] < first["requests"]
    assert any("fixed -> regressed" in line["text"] for line in third["lines"])
    assert not any("regressed" in line["text"] for line in without["lines"])


def test_visitors_are_separate_and_can_be_forgotten(client: TestClient) -> None:
    first, second = start(client), start(client)
    assess(client, first, 1)
    assert client.get("/api/memory", headers=first).json()["findings"]
    assert client.get("/api/memory", headers=second).json()["findings"] == []
    client.post("/api/forget", headers=first)
    assert client.get("/api/memory", headers=first).json()["findings"] == []


def test_missing_or_expired_session_is_refused(client: TestClient) -> None:
    expired = f"{int(time.time()) - main.KEEP_SECONDS - 5}.{'a' * 32}"
    for session in ("", "nonsense", expired):
        headers = {"X-Showcase-Session": session}
        assert client.get("/api/memory", headers=headers).status_code == 401


def test_only_expired_showcase_spaces_are_erased(
    client: TestClient, geniffy: FakeGeniffy
) -> None:
    old = f"{main.SPACE_PREFIX}1700000000_abc"
    for name in (old, "sv_local_customer_abc"):
        geniffy.space(name).add("note", labels={})
    start(client)
    assert list(geniffy._spaces) == ["sv_local_customer_abc"]


def test_daily_limit_stops_new_sessions(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "sessions_today", main.DailyLimit(1))
    assert client.post("/api/sessions").status_code == 200
    assert client.post("/api/sessions").status_code == 429
