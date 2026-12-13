"""Run from backend/: python3 -m venv .venv, .venv/bin/pip install -r requirements.txt "pytest<9", then .venv/bin/python -m pytest tests"""

import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT / "demo"), str(ROOT / "backend"), str(ROOT / "cli")]

from tests.memory.conftest import FakeGeniffy  # noqa: E402

from app import auth, main  # noqa: E402


ISSUER = "https://clerk.test"
PUBLIC_URL = "https://api.test"
WEBSITE = "https://site.test"


class Signer:
    """Stands in for Clerk: signs tokens with a key the verifier is told to trust."""

    def __init__(self) -> None:
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public = self.private.public_key()

    def get_signing_key_from_jwt(self, _token: str) -> Any:
        return SimpleNamespace(key=self.public)

    def token(self, typ: str = "JWT", private: Any = None, **claims: Any) -> str:
        body = {"iss": ISSUER, "iat": int(time.time()), "exp": int(time.time()) + 600, **claims}
        return jwt.encode(body, private or self.private, algorithm="RS256", headers={"typ": typ})

    def agent(self, user: str = "user_1", **claims: Any) -> dict[str, str]:
        claims = {"sub": user, "aud": f"{PUBLIC_URL}/mcp", "client_id": "agent", **claims}
        return {"Authorization": f"Bearer {self.token('at+jwt', **claims)}"}

    def website(self, user: str = "user_1", **claims: Any) -> dict[str, str]:
        claims = {"sub": user, "sid": "sess_1", "azp": WEBSITE, **claims}
        return {"Authorization": f"Bearer {self.token(**claims)}"}


@pytest.fixture
def signer() -> Iterator[Signer]:
    signer = Signer()
    settings = auth.Settings(issuer=ISSUER, public_url=PUBLIC_URL, origins=(WEBSITE,))
    auth.set_verifier(auth.ClerkVerifier(settings, keys=signer))
    yield signer
    auth.set_verifier(None)


@pytest.fixture
def geniffy(monkeypatch: pytest.MonkeyPatch) -> FakeGeniffy:
    fake = FakeGeniffy()
    fake.spaces = lambda: [{"space": name} for name in fake._spaces]
    monkeypatch.setattr(main, "get_client", lambda: fake)
    monkeypatch.setattr("securityvalley.memory.store.get_client", lambda: fake)
    monkeypatch.setattr("securityvalley.memory.account.get_client", lambda: fake)
    return fake


@pytest.fixture
def client(geniffy: FakeGeniffy, signer: Signer) -> Iterator[TestClient]:
    with TestClient(main.app) as test_client:
        yield test_client
