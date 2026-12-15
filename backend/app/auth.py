"""Who is calling: Clerk tokens, checked against the instance's public keys.

Two kinds of token reach this API, and each is accepted only where it belongs:
- an OAuth access token, which a coding agent gets by signing in through /mcp, and
- a session token, which the website sends for the signed-in person.
"""

import os
from dataclasses import dataclass
from functools import cached_property
from typing import Annotated, Any

import jwt
from fastapi import Depends, Header, HTTPException


ALGORITHMS = ["RS256"]
LEEWAY_SECONDS = 10


class InvalidToken(Exception):  # noqa: N818
    """The token was refused. The message is safe to show."""


@dataclass(frozen=True)
class Settings:
    issuer: str
    public_url: str
    origins: tuple[str, ...]

    @property
    def mcp_url(self) -> str:
        return f"{self.public_url}/mcp"

    @property
    def configured(self) -> bool:
        return bool(self.issuer and self.public_url)


def settings_from_env() -> Settings:
    origins = os.getenv("ALLOWED_ORIGINS", "")
    return Settings(
        issuer=os.getenv("CLERK_ISSUER", "").rstrip("/"),
        public_url=os.getenv("PUBLIC_URL", "").rstrip("/"),
        origins=tuple(o.strip().rstrip("/") for o in origins.split(",") if o.strip()),
    )


class ClerkVerifier:
    def __init__(self, settings: Settings, keys: Any | None = None) -> None:
        self.settings = settings
        self._keys = keys

    @cached_property
    def keys(self) -> Any:
        # Clerk publishes its signing keys here. They are fetched once and cached.
        return self._keys or jwt.PyJWKClient(
            f"{self.settings.issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600
        )

    def _decode(
        self, token: str, audience: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not self.settings.configured:
            raise InvalidToken("Sign-in is not set up on this server.")
        try:
            header = jwt.get_unverified_header(token)
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                issuer=self.settings.issuer,
                audience=audience,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "sub"], "verify_aud": audience is not None},
            )
        except jwt.PyJWTError as e:
            raise InvalidToken("The token is not valid. Sign in again.") from e
        return header, claims

    def agent_user(self, token: str) -> str:
        """The user behind an OAuth access token issued for this MCP server."""
        header, claims = self._decode(token, audience=self.settings.mcp_url)
        # A session token is signed by the same keys. Only an access token may call tools.
        if str(header.get("typ", "")).lower() != "at+jwt":
            raise InvalidToken("This is not an access token for Security Valley.")
        return str(claims["sub"])

    def website_user(self, token: str) -> str:
        """The user behind a session token from the website."""
        header, claims = self._decode(token)
        if str(header.get("typ", "")).lower() == "at+jwt" or "sid" not in claims:
            raise InvalidToken("This is not a website session.")
        if claims.get("sts") == "pending":
            raise InvalidToken("Finish signing up first.")
        # azp is the page that asked for the token. Only our own website may. With no
        # origins set, nobody is the website, so refuse rather than skip the check.
        if not self.settings.origins:
            raise InvalidToken("Website sign-in is not set up: ALLOWED_ORIGINS is empty.")
        if claims.get("azp") not in self.settings.origins:
            raise InvalidToken("This session belongs to another website.")
        return str(claims["sub"])


_verifier: ClerkVerifier | None = None


def get_verifier() -> ClerkVerifier:
    global _verifier  # noqa: PLW0603
    if _verifier is None:
        _verifier = ClerkVerifier(settings_from_env())
    return _verifier


def set_verifier(verifier: ClerkVerifier | None) -> None:
    global _verifier  # noqa: PLW0603
    _verifier = verifier


def bearer(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise InvalidToken("Sign in first.")
    return token.strip()


def website_user(authorization: Annotated[str, Header()] = "") -> str:
    try:
        return get_verifier().website_user(bearer(authorization))
    except InvalidToken as e:
        raise HTTPException(401, str(e)) from e


WebsiteUser = Annotated[str, Depends(website_user)]


def agent_user(authorization: Annotated[str, Header()] = "") -> str:
    """For the CLI's calls: the same OAuth access token a coding agent uses for /mcp."""
    try:
        return get_verifier().agent_user(bearer(authorization))
    except InvalidToken as e:
        raise HTTPException(401, str(e)) from e


AgentUser = Annotated[str, Depends(agent_user)]
