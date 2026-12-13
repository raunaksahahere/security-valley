"""The signed-in person's tokens, kept in ~/.securityvalley/credentials.json (owner-only)."""

import json
import os
import time
from pathlib import Path
from typing import TypedDict


class Credentials(TypedDict, total=False):
    api_url: str  # the Security Valley API these tokens are for
    issuer: str  # Clerk, which issued them
    client_id: str  # this CLI's registration with Clerk
    resource: str  # what the tokens are for: the API's MCP address
    access_token: str
    refresh_token: str
    expires_at: int  # Unix time
    workspace: str
    email: str


def get_credentials_path() -> Path:
    directory = Path(os.getenv("SECURITYVALLEY_HOME") or Path.home() / ".securityvalley")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory / "credentials.json"


def get_credentials() -> Credentials | None:
    path = get_credentials_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_credentials(credentials: Credentials) -> None:
    path = get_credentials_path()
    # Created owner-only from the start, so the tokens are never readable by others.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(credentials, f, indent=2)
    if os.name != "nt":
        path.chmod(0o600)


def clear_credentials() -> None:
    get_credentials_path().unlink(missing_ok=True)


def is_authenticated() -> bool:
    credentials = get_credentials()
    return bool(credentials and (credentials.get("refresh_token") or not _expired(credentials)))


def _expired(credentials: Credentials, margin: int = 60) -> bool:
    return int(credentials.get("expires_at", 0)) <= time.time() + margin
