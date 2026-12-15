"""The showcase, now for signed-in visitors only."""

import pytest
from conftest import ISSUER, PUBLIC_URL, Signer
from fastapi.testclient import TestClient
from tests.memory.conftest import FakeGeniffy

from app import auth, main


def assess(client: TestClient, headers: dict[str, str], release: int, memory: bool = True) -> dict:
    body = {"release": release, "use_memory": memory}
    return client.post("/api/assess", json=body, headers=headers).json()


def test_memory_finds_the_regression_with_fewer_requests(
    client: TestClient, signer: Signer
) -> None:
    visitor = signer.website()
    first = assess(client, visitor, 1)
    assess(client, visitor, 2)
    third = assess(client, visitor, 3)
    without = assess(client, visitor, 3, memory=False)

    assert third["requests"] < first["requests"]
    assert any("fixed -> regressed" in line["text"] for line in third["lines"])
    assert not any("regressed" in line["text"] for line in without["lines"])


def test_visitors_are_separate_and_can_be_forgotten(client: TestClient, signer: Signer) -> None:
    first, second = signer.website("user_a"), signer.website("user_b")
    assess(client, first, 1)
    assert client.get("/api/memory", headers=first).json()["findings"]
    assert client.get("/api/memory", headers=second).json()["findings"] == []
    client.post("/api/forget", headers=first)
    assert client.get("/api/memory", headers=first).json()["findings"] == []


def test_showcase_needs_a_website_session(client: TestClient, signer: Signer) -> None:
    refused = [
        {},
        {"Authorization": "Bearer nonsense"},
        signer.agent(),  # an agent's token is not a website session
        signer.website(azp="https://evil.test"),
        signer.website(exp=0),
    ]
    for headers in refused:
        assert client.get("/api/memory", headers=headers).status_code == 401


def test_no_allowed_origins_refuses_every_website_session(
    client: TestClient, signer: Signer
) -> None:
    # ALLOWED_ORIGINS is set by hand on Render, so an empty one must close the door, not open it.
    settings = auth.Settings(issuer=ISSUER, public_url=PUBLIC_URL, origins=())
    auth.set_verifier(auth.ClerkVerifier(settings, keys=signer))
    for headers in (signer.website(), signer.website(azp="https://evil.test")):
        response = client.get("/api/memory", headers=headers)
        assert response.status_code == 401
        assert "ALLOWED_ORIGINS" in response.json()["detail"]


def test_only_expired_anonymous_showcase_spaces_are_erased(
    client: TestClient, geniffy: FakeGeniffy, signer: Signer
) -> None:
    assess(client, signer.website(), 1)
    old = f"{main.SPACE_PREFIX}1700000000_abc"
    for name in (old, "sv_local_customer_abc"):
        geniffy.space(name).add("note", labels={})
    main.forget_expired()
    assert old not in geniffy._spaces
    assert "sv_local_customer_abc" in geniffy._spaces
    assert client.get("/api/memory", headers=signer.website()).json()["findings"]


def test_daily_limit_stops_actions(
    client: TestClient, signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "actions_today", main.DailyLimit(1))
    assert client.get("/api/memory", headers=signer.website()).status_code == 200
    assert client.get("/api/memory", headers=signer.website()).status_code == 429


def test_health_answers_uptime_monitors(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.head("/health").status_code == 200
