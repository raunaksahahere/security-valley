"""Showcase API for Render: lets a visitor watch the CLI's memory work across sessions."""

import hashlib
import re
import secrets
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from shop import make_server

from securityvalley.memory import Asset, AssetMemory, MemoryUnavailableError
from securityvalley.memory.store import get_client

from .probes import assess


SPACE_PREFIX = "sv_showcase_"
KEEP_SECONDS = 24 * 3600
MAX_SESSIONS_PER_DAY = 200
MAX_ACTIONS_PER_DAY = 1500
_SESSION = re.compile(r"(\d{10})\.([\w-]{32})")


class DailyLimit:
    """A ceiling for the whole service, so a public page cannot use up the Geniffy plan."""

    def __init__(self, most: int) -> None:
        self._most, self._day, self._used = most, 0, 0
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            today = int(time.time() // 86400)
            if today != self._day:
                self._day, self._used = today, 0
            if self._used >= self._most:
                raise HTTPException(429, "The showcase is at its limit for today. Try the CLI.")
            self._used += 1


shops: dict[int, str] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # The vulnerable shop listens on loopback only. Visitors never reach it directly.
    servers = []
    for release in (1, 2, 3):
        server = make_server(0, release)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        shops[release] = f"http://127.0.0.1:{server.server_port}"
        servers.append(server)
    yield
    for server in servers:
        server.shutdown()


app = FastAPI(title="Security Valley showcase", lifespan=lifespan)
sessions_today = DailyLimit(MAX_SESSIONS_PER_DAY)
actions_today = DailyLimit(MAX_ACTIONS_PER_DAY)


@app.exception_handler(MemoryUnavailableError)
def memory_unavailable(_request: Request, _error: MemoryUnavailableError) -> JSONResponse:
    return JSONResponse({"detail": "Geniffy did not answer. Try again shortly."}, status_code=502)


def _space(session: str) -> str:
    match = _SESSION.fullmatch(session)
    if match is None or int(match[1]) < time.time() - KEEP_SECONDS:
        raise HTTPException(401, "This showcase session has ended. Start a new one.")
    # The session is the visitor's secret, so only its hash is used as a name.
    return f"{SPACE_PREFIX}{match[1]}_{hashlib.sha256(session.encode()).hexdigest()[:24]}"


def visitor_space(x_showcase_session: Annotated[str, Header()] = "") -> str:
    space = _space(x_showcase_session)
    actions_today.take()
    return space


VisitorSpace = Annotated[str, Depends(visitor_space)]


def open_memory(space: str, release: int = 1) -> AssetMemory:
    asset = Asset("shop.test", "web_application", space, shops[release])
    return AssetMemory(asset, run=f"release-{release}")


def forget_expired() -> None:
    client = get_client()
    for held in client.spaces():
        name = str(held.get("space") or "")
        created = name.removeprefix(SPACE_PREFIX).split("_")[0]
        if not name.startswith(SPACE_PREFIX) or not created.isdecimal():
            continue
        if int(created) < time.time() - KEEP_SECONDS:
            client.forget_space(name)


class AssessBody(BaseModel):
    release: Literal[1, 2, 3]
    use_memory: bool = True


class DecisionBody(BaseModel):
    text: str = Field(min_length=3, max_length=200)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/sessions")
def start_session() -> dict[str, str]:
    sessions_today.take()
    forget_expired()
    return {"session": f"{int(time.time())}.{secrets.token_urlsafe(24)}"}


@app.post("/api/assess")
def run_assessment(body: AssessBody, space: VisitorSpace) -> dict[str, Any]:
    memory = open_memory(space, body.release) if body.use_memory else None
    lines, requests = assess(shops[body.release], memory)
    return {"lines": lines, "requests": requests}


@app.get("/api/memory")
def show_memory(space: VisitorSpace) -> dict[str, Any]:
    memory = open_memory(space)
    return {
        "findings": [
            f.model_dump(include={"id", "title", "severity", "status", "history"})
            for f in memory.findings()
        ],
        "dead_ends": [
            d.model_dump(include={"area", "attempted", "reason"}) for d in memory.dead_ends()
        ],
        "decisions": [d.model_dump(include={"id", "text"}) for d in memory.decisions()],
    }


@app.post("/api/decisions")
def save_decision(body: DecisionBody, space: VisitorSpace) -> dict[str, str]:
    return {"id": open_memory(space).decide(body.text).id}


@app.post("/api/forget")
def forget(space: VisitorSpace) -> dict[str, bool]:
    open_memory(space).forget()
    return {"forgotten": True}
