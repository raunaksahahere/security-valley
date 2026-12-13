import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import httpx
import pytest

from securityvalley.auth import credentials, oauth


API = "https://api.test"
ISSUER = "https://clerk.test"


class FakeClerk:
    """The API's metadata and Clerk's endpoints, answered in memory."""

    def __init__(self, registration: bool = True) -> None:
        self.registration = registration
        self.registered: list[dict[str, Any]] = []
        self.token_requests: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == f"{API}/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(
                200, json={"resource": f"{API}/mcp", "authorization_servers": [ISSUER]}
            )
        if url == f"{ISSUER}/.well-known/oauth-authorization-server":
            metadata = {
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/oauth/authorize",
                "token_endpoint": f"{ISSUER}/oauth/token",
            }
            if self.registration:
                metadata["registration_endpoint"] = f"{ISSUER}/oauth/register"
            return httpx.Response(200, json=metadata)
        if url == f"{ISSUER}/oauth/register":
            self.registered.append(json.loads(request.content))
            return httpx.Response(201, json={"client_id": "client_cli"})
        if url == f"{ISSUER}/oauth/token":
            form = dict(urllib.parse.parse_qsl(request.content.decode()))
            self.token_requests.append(form)
            return httpx.Response(
                200,
                json={
                    "access_token": f"at_{len(self.token_requests)}",
                    "expires_in": 3600,
                    "refresh_token": "rt",
                },
            )
        if url == f"{ISSUER}/oauth/userinfo":
            return httpx.Response(200, json={"email": "dev@example.test"})
        return httpx.Response(404)


@pytest.fixture
def clerk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeClerk:
    fake = FakeClerk()
    real = httpx.Client
    transport = httpx.MockTransport(fake)
    monkeypatch.setattr(oauth.httpx, "Client", lambda **_: real(transport=transport))
    monkeypatch.setenv("SECURITYVALLEY_API_URL", API)
    monkeypatch.setenv("SECURITYVALLEY_HOME", str(tmp_path))
    monkeypatch.setattr(oauth, "CALLBACK_PORT", 54399)
    return fake


def browser(answer: dict[str, str] | None = None) -> Any:
    """Stands in for the person: follows the link and lands on the callback."""

    def open_url(url: str) -> bool:
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        reply = answer if answer is not None else {"code": "the-code", "state": query["state"]}
        target = f"{query['redirect_uri']}?{urllib.parse.urlencode(reply)}"
        threading.Thread(target=lambda: urllib.request.urlopen(target).read(), daemon=True).start()  # noqa: S310
        return True

    return open_url


def test_login_registers_once_and_uses_pkce_for_the_api(clerk: FakeClerk) -> None:
    signed_in = oauth.login(browser())
    assert signed_in["client_id"] == "client_cli"
    assert signed_in["resource"] == f"{API}/mcp"
    assert signed_in["email"] == "dev@example.test"
    exchange = clerk.token_requests[0]
    assert exchange["code"] == "the-code"
    assert exchange["resource"] == f"{API}/mcp"
    assert len(exchange["code_verifier"]) >= 43
    assert clerk.registered[0]["token_endpoint_auth_method"] == "none"  # noqa: S105

    credentials.save_credentials(signed_in)
    oauth.login(browser())
    assert len(clerk.registered) == 1  # the client id is reused


def test_a_forged_answer_is_refused(clerk: FakeClerk) -> None:
    with pytest.raises(oauth.AuthError, match="did not match"):
        oauth.login(browser({"code": "x", "state": "someone-else"}))


def test_without_dynamic_registration_the_fix_is_named(clerk: FakeClerk) -> None:
    clerk.registration = False
    with pytest.raises(oauth.AuthError, match="dynamic client registration"):
        oauth.login(browser())


def test_an_expiring_token_is_refreshed_and_saved(clerk: FakeClerk) -> None:
    credentials.save_credentials(
        {
            "issuer": ISSUER,
            "client_id": "client_cli",
            "access_token": "old",
            "refresh_token": "rt",
            "expires_at": int(time.time()) + 5,
            "resource": f"{API}/mcp",
        }
    )
    assert oauth.access_token() == "at_1"
    assert clerk.token_requests[0]["grant_type"] == "refresh_token"
    assert credentials.get_credentials()["access_token"] == "at_1"  # type: ignore[index]  # noqa: S105
    assert oauth.access_token() == "at_1"  # still valid, so no second refresh


def test_credentials_are_owner_only(clerk: FakeClerk) -> None:
    credentials.save_credentials({"access_token": "x"})
    assert credentials.get_credentials_path().stat().st_mode & 0o777 == 0o600


def test_nobody_signed_in(clerk: FakeClerk) -> None:
    with pytest.raises(oauth.AuthError, match="Sign in first"):
        oauth.access_token()
