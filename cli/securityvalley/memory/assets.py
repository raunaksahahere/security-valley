"""Give every tested asset one stable identity, and so one Geniffy space."""

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


DEFAULT_WORKSPACE = "local"
_DEFAULT_PORTS = {"http": 80, "https": 443}


# Set once someone signs in, so every asset lands in their own workspace.
_signed_in_workspace: str | None = None


def set_workspace(workspace: str | None) -> None:
    global _signed_in_workspace  # noqa: PLW0603
    _signed_in_workspace = workspace


@dataclass(frozen=True)
class Asset:
    identity: str
    kind: str
    space: str
    base_url: str | None = None


def _slug(text: str, limit: int) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-") or "asset"


def _repository_identity(url: str) -> str:
    scp_style = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", url)
    if scp_style:
        host, path = scp_style.groups()
    else:
        parts = urlsplit(url)
        host, path = parts.hostname or "", parts.path
    return f"{host.lower()}/{path.strip('/').removesuffix('.git').lower()}"


def _git_origin(path: str) -> str | None:
    """The checkout's remote, so a clone on another machine reaches the same memory."""
    try:
        top, origin = (
            subprocess.run(  # noqa: S603
                ["git", "-C", path, *command],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout.strip()
            for command in (["rev-parse", "--show-toplevel"], ["remote", "get-url", "origin"])
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if not origin:
        return None
    subdir = os.path.relpath(Path(path).resolve(), Path(top).resolve())
    identity = _repository_identity(origin)
    return identity if subdir == "." else f"{identity}/{subdir}"


def _web_identity(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError(f"No host in target URL: {url}")
    netloc = f"[{host}]" if ":" in host else host
    if parts.port and parts.port != _DEFAULT_PORTS.get(parts.scheme):
        netloc = f"{netloc}:{parts.port}"
    return netloc, f"{parts.scheme}://{netloc}"


def asset_from_target(
    target_type: str, details: dict[str, Any], workspace: str | None = None
) -> Asset:
    """Name the asset behind a CLI target. `workspace` keeps teams apart on one Geniffy key."""
    workspace = workspace or _signed_in_workspace
    workspace = workspace or os.getenv("SECURITYVALLEY_WORKSPACE") or DEFAULT_WORKSPACE
    base_url = None

    if target_type == "web_application":
        identity, base_url = _web_identity(details["target_url"])
    elif target_type == "repository":
        identity = _repository_identity(details["target_repo"])
    elif target_type == "ip_address":
        identity = details["target_ip"]
    elif target_type == "local_code":
        path = details["target_path"]
        identity = _git_origin(path) or f"file:{Path(path).resolve()}"
    else:
        raise ValueError(f"Unknown target type: {target_type}")

    return Asset(
        identity=identity,
        kind=target_type,
        space=space_for(workspace, identity),
        base_url=base_url,
    )


def space_for(workspace: str, identity: str) -> str:
    # The hash keeps two assets whose slugs collide, or two workspaces, in separate spaces.
    digest = hashlib.sha256(f"{workspace}\0{identity}".encode()).hexdigest()[:12]
    return f"sv_{_slug(workspace, 24)}_{_slug(identity, 48)}_{digest}"
