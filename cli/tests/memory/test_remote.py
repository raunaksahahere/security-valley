from typing import Any

import httpx
import pytest
from geniffy import GeniffyError

from securityvalley.memory import AssetMemory, DeadEnd, Finding
from securityvalley.memory.assets import asset_from_target
from securityvalley.memory.remote import RemoteGeniffy, serve

from .conftest import FakeGeniffy


class Api:
    """Plays the Security Valley API: runs each call with serve(), like backend/app/main.py."""

    def __init__(self, geniffy: FakeGeniffy) -> None:
        self.geniffy = geniffy
        self.registered: list[dict[str, Any]] = []
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token"
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "nope"})
        body = httpx.Request("POST", "/", content=request.content).read()
        payload = __import__("json").loads(body)
        path = request.url.path.removeprefix("/api/cli/")
        if path == "memory":
            space = self.geniffy.space(payload["space"])
            return httpx.Response(200, json=serve(space, payload["operation"], payload["args"]))
        if path == "assets":
            self.registered.append(payload)
            return httpx.Response(200, json={"ok": True})
        if path == "forget":
            self.geniffy.forget_space(payload["space"])
            return httpx.Response(200, json={"forgotten": True})
        return httpx.Response(404)


@pytest.fixture
def api(geniffy: FakeGeniffy) -> Api:
    return Api(geniffy)


@pytest.fixture
def remote(api: Api) -> RemoteGeniffy:
    client = RemoteGeniffy("https://api.test", lambda: "token")
    client._http = httpx.Client(transport=httpx.MockTransport(api))
    return client


def test_memory_works_the_same_through_the_api(
    remote: RemoteGeniffy, api: Api, geniffy: FakeGeniffy
) -> None:
    asset = asset_from_target("web_application", {"target_url": "https://shop.test"}, "u1")
    memory = AssetMemory(asset, client=remote, run="scan-1")
    assert api.registered[0]["identity"] == "shop.test"

    memory.save_finding(Finding(title="SQL injection", severity="high", endpoint="GET /s"))
    memory.save_dead_end(DeadEnd(area="GET /p", attempted="IDOR", reason="checked"))
    decision = memory.decide("Staging only.")
    assert [f.title for f in memory.findings()] == ["SQL injection"]
    assert memory.finding("nope") is None
    assert [d.area for d in memory.dead_ends()] == ["GET /p"]
    assert memory.correct_decision(decision.id, "Staging and preview.") is not None

    geniffy.space(asset.space).add("A learned note", labels={})
    assert "A learned note" in memory.briefing("cue")
    memory.save_handoff("Done.")

    memory.forget()
    assert asset.space not in geniffy._spaces


def test_unknown_operations_are_refused(geniffy: FakeGeniffy) -> None:
    with pytest.raises(ValueError, match="Unknown operation"):
        serve(geniffy.space("sv_x"), "forget_space", {})


def test_a_refusal_becomes_a_memory_error(remote: RemoteGeniffy, api: Api) -> None:
    api.status = 403
    with pytest.raises(GeniffyError, match="403"):
        remote.space("sv_u1_x").briefing(cue="x")
    api.status = 401
    with pytest.raises(GeniffyError, match="login"):
        remote.space("sv_u1_x").briefing(cue="x")
