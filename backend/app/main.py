"""The Security Valley API on Render.

- /mcp: the MCP server, for coding agents signed in through Clerk.
- /api/account and /api/assets: what a signed-in person sees on the website.
- /api/assess and friends: the showcase, where a signed-in visitor watches memory work.
"""

import json
import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from shop import make_server
from starlette.routing import Route

from securityvalley.memory import Asset, AssetMemory, MemoryUnavailableError, report
from securityvalley.memory.account import SAMPLE as SAMPLE_SPACE
from securityvalley.memory.account import Account, workspace_for
from securityvalley.memory.remote import OPERATIONS, serve
from securityvalley.memory.store import get_client

from .auth import AgentUser, WebsiteUser, get_verifier
from .mcp_server import DailyCalls, SignedIn, new_session_manager, protected_resource
from .probes import assess


logger = logging.getLogger(__name__)


SPACE_PREFIX = "sv_showcase_"
KEEP_SECONDS = 24 * 3600
MAX_ACTIONS_PER_DAY = 1500
CLI_CALLS_PER_USER_PER_DAY = 5000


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
                raise HTTPException(429, "Security Valley is at its limit for today.")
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
    threading.Thread(target=forget_expired, daemon=True).start()
    async with new_session_manager().run():
        yield
    for server in servers:
        server.shutdown()


app = FastAPI(title="Security Valley", lifespan=lifespan)
# Every call carries a bearer token and no cookies, so any origin may ask. MCP clients that
# run in a browser need this for the sign-in metadata.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Mcp-Protocol-Version", "Mcp-Session-Id"],
    expose_headers=["WWW-Authenticate", "Mcp-Session-Id"],
)
app.router.routes.append(Route("/mcp", endpoint=SignedIn(), methods=["GET", "POST", "DELETE"]))
actions_today = DailyLimit(MAX_ACTIONS_PER_DAY)
cli_calls_today = DailyCalls(CLI_CALLS_PER_USER_PER_DAY)


@app.exception_handler(MemoryUnavailableError)
def memory_unavailable(_request: Request, _error: MemoryUnavailableError) -> JSONResponse:
    return JSONResponse({"detail": "Geniffy did not answer. Try again shortly."}, status_code=502)


def visitor_space(user: WebsiteUser) -> str:
    """Each signed-in visitor gets one showcase space of their own."""
    actions_today.take()
    return f"{SPACE_PREFIX}{workspace_for(user)}"


VisitorSpace = Annotated[str, Depends(visitor_space)]


def open_memory(space: str, release: int = 1) -> AssetMemory:
    asset = Asset("shop.test", "web_application", space, shops[release])
    return AssetMemory(asset, run=f"release-{release}")


def forget_expired() -> None:
    """Erase the anonymous showcase spaces from before sign-in, once they are a day old."""
    try:
        client = get_client()
        for held in client.spaces():
            name = str(held.get("space") or "")
            created = name.removeprefix(SPACE_PREFIX).split("_")[0]
            if not name.startswith(SPACE_PREFIX) or not created.isdecimal():
                continue
            if int(created) < time.time() - KEEP_SECONDS:
                client.forget_space(name)
    except Exception:
        logger.warning("Could not erase old showcase spaces", exc_info=True)


class AssessBody(BaseModel):
    release: Literal[1, 2, 3]
    use_memory: bool = True


class DecisionBody(BaseModel):
    text: str = Field(min_length=3, max_length=200)


# HEAD too: uptime monitors such as UptimeRobot check with HEAD, which keeps the free
# instance awake.
@app.api_route("/health", methods=["GET", "HEAD"])
def health() -> dict[str, str]:
    return {"status": "ok"}


# Sign-in for agents. Clerk issues the tokens and this server only checks them.


@app.get("/.well-known/oauth-protected-resource")
@app.get("/.well-known/oauth-protected-resource/mcp")
def resource_metadata() -> dict[str, Any]:
    return protected_resource()


_issuer_metadata: dict[str, Any] = {}


@app.get("/.well-known/oauth-authorization-server")
def issuer_metadata() -> dict[str, Any]:
    """Clerk's metadata, for MCP clients that still look for it on the server's own host."""
    if not _issuer_metadata:
        issuer = get_verifier().settings.issuer
        if not issuer:
            raise HTTPException(503, "Sign-in is not set up on this server.")
        try:
            response = httpx.get(f"{issuer}/.well-known/oauth-authorization-server", timeout=10)
            response.raise_for_status()
        except httpx.HTTPError as e:
            raise HTTPException(502, "Clerk did not answer. Try again shortly.") from e
        _issuer_metadata.update(response.json())
    return _issuer_metadata


# The signed-in person's own memory, for the website


def _owned(account: Account, space: str) -> AssetMemory:
    memory = account.owned(space)
    if memory is None:
        raise HTTPException(404, "No such asset in your memory.")
    return memory


@app.get("/api/account")
def show_account(user: WebsiteUser) -> dict[str, Any]:
    actions_today.take()
    account = Account(user)
    return {
        "mcp_url": get_verifier().settings.mcp_url,
        "assets": [entry.model_dump() for entry in account.assets()],
        "activity": [event.model_dump() for event in account.activity(50)],
    }


@app.get("/api/assets/{space}")
def show_asset(space: str, user: WebsiteUser) -> dict[str, Any]:
    actions_today.take()
    memory = _owned(Account(user), space)
    return {"asset": memory.asset.identity, "base_url": memory.asset.base_url, **_memory(memory)}


@app.get("/api/assets/{space}/assessment")
def show_assessment(space: str, user: WebsiteUser) -> dict[str, Any]:
    """The report's data for the dashboard: findings with proof, CVSS, impact and fix."""
    actions_today.take()
    return report.build(_owned(Account(user), space))


REPORT_TYPES = {
    "pdf": ("pdf", "application/pdf"),
    "markdown": ("md", "text/markdown; charset=utf-8"),
    "json": ("json", "application/json"),
}


Format = Literal["pdf", "markdown", "json"]
ClientName = Annotated[str, Query(max_length=120)]


def _report_file(data: dict[str, Any], format: Format) -> Response:
    if format == "pdf":
        body: bytes = report.to_pdf(data)
    elif format == "markdown":
        body = report.to_markdown(data).encode()
    else:
        body = json.dumps(data, indent=2, ensure_ascii=False).encode()
    extension, media_type = REPORT_TYPES[format]
    return Response(
        body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{report.filename(data, extension)}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/api/assets/{space}/report")
def download_report(  # noqa: PLR0913
    space: str,
    user: WebsiteUser,
    format: Format = "pdf",
    client: ClientName = "",
    prepared_by: ClientName = "",
    reviewed_by: ClientName = "",
) -> Response:
    actions_today.take()
    account = Account(user)
    memory = _owned(account, space)
    engagement = {"client": client, "prepared_by": prepared_by, "reviewed_by": reviewed_by}
    data = report.build(memory, engagement=engagement)
    account.keep_report(space, data, format)
    account.log("report", memory.asset.identity, f"Downloaded the {format} report")
    return _report_file(data, format)


@app.get("/api/assets/{space}/reports")
def list_reports(space: str, user: WebsiteUser) -> dict[str, Any]:
    """Every version of this asset's report that was downloaded, newest first."""
    actions_today.take()
    account = Account(user)
    _owned(account, space)
    return {"reports": [entry.model_dump() for entry in account.reports(space)]}


def _issued_file(account: Account, space: str, report_id: str, format: Format) -> Response:
    data = account.issued_report(space, report_id)
    if data is None:
        raise HTTPException(404, "No such report, or its kept copy no longer matches its hash.")
    account.keep_report(space, data, format)
    return _report_file(data, format)


@app.get("/api/assets/{space}/reports/{report_id}")
def download_issued(
    space: str, report_id: str, user: WebsiteUser, format: Format = "pdf"
) -> Response:
    """A report exactly as it was first downloaded, whatever has changed since."""
    actions_today.take()
    account = Account(user)
    memory = _owned(account, space)
    response = _issued_file(account, space, report_id, format)
    account.log("report", memory.asset.identity, f"Downloaded report {report_id} again as {format}")
    return response


# A finished assessment of the demo shop, made by the real code across four releases, so a new
# account can see the dashboard and its reports before connecting an agent.
SAMPLE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "sample-assessment.json").read_text(encoding="utf-8")
)


@app.get("/api/sample/assessment")
def show_sample(user: WebsiteUser) -> dict[str, Any]:
    actions_today.take()
    return SAMPLE


@app.get("/api/sample/report")
def download_sample(
    user: WebsiteUser,
    format: Format = "pdf",
    client: ClientName = "",
    prepared_by: ClientName = "",
    reviewed_by: ClientName = "",
) -> Response:
    actions_today.take()
    engagement = {"client": client, "prepared_by": prepared_by, "reviewed_by": reviewed_by}
    data = report.with_engagement(SAMPLE, engagement)
    Account(user).keep_report(SAMPLE_SPACE, data, format)
    return _report_file(data, format)


@app.get("/api/sample/reports")
def list_sample_reports(user: WebsiteUser) -> dict[str, Any]:
    actions_today.take()
    return {"reports": [entry.model_dump() for entry in Account(user).reports(SAMPLE_SPACE)]}


@app.get("/api/sample/reports/{report_id}")
def download_sample_issued(report_id: str, user: WebsiteUser, format: Format = "pdf") -> Response:
    actions_today.take()
    return _issued_file(Account(user), SAMPLE_SPACE, report_id, format)


@app.post("/api/assets/{space}/forget")
def forget_asset(space: str, user: WebsiteUser) -> dict[str, bool]:
    actions_today.take()
    account = Account(user)
    memory = _owned(account, space)
    account.drop(space)
    account.log("forget", memory.asset.identity, "Erased from the website")
    return {"forgotten": True}


def _memory(memory: AssetMemory) -> dict[str, Any]:
    return {
        "findings": [
            f.model_dump(
                include={"id", "title", "severity", "status", "endpoint", "category", "history"}
            )
            for f in memory.findings()
        ],
        "dead_ends": [
            d.model_dump(include={"id", "area", "attempted", "reason", "retry_when"})
            for d in memory.dead_ends()
        ],
        "decisions": [d.model_dump(include={"id", "text", "at"}) for d in memory.decisions()],
    }


# The signed-in CLI. It has no Geniffy key, so its memory calls come here (memory/remote.py).


class CliAsset(BaseModel):
    identity: str = Field(min_length=1, max_length=500)
    kind: Literal["web_application", "repository", "ip_address", "local_code"]
    space: str = Field(max_length=120)
    base_url: str | None = None
    action: str = Field(default="", max_length=120)


class CliCall(BaseModel):
    space: str = Field(max_length=120)
    operation: str
    args: dict[str, Any] = Field(default_factory=dict)


class CliSpace(BaseModel):
    space: str = Field(max_length=120)


def cli_account(user: AgentUser) -> Account:
    try:
        cli_calls_today.take(user)
    except ValueError as e:
        raise HTTPException(429, str(e)) from e
    return Account(user)


CliAccount = Annotated[Account, Depends(cli_account)]


@app.post("/api/cli/whoami")
def cli_whoami(account: CliAccount) -> dict[str, Any]:
    return {"workspace": account.workspace, "assets": len(account.assets())}


@app.post("/api/cli/assets")
def cli_asset(body: CliAsset, account: CliAccount) -> dict[str, bool]:
    if not account.adopt(body.identity, body.kind, body.space, body.base_url):
        raise HTTPException(403, "That space does not belong to this account.")
    if body.action:
        account.log("cli", body.identity, f"CLI run {body.action}")
    return {"ok": True}


@app.post("/api/cli/memory")
def cli_memory(body: CliCall, account: CliAccount) -> Any:
    if body.operation not in OPERATIONS:
        raise HTTPException(400, "Unknown memory operation.")
    if not account.can_use(body.space):
        raise HTTPException(403, "That space does not belong to this account.")
    try:
        return serve(get_client().space(body.space), body.operation, body.args)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(400, "The memory call was not understood.") from e


@app.post("/api/cli/forget")
def cli_forget(body: CliSpace, account: CliAccount) -> dict[str, bool]:
    if not account.can_use(body.space):
        raise HTTPException(403, "That space does not belong to this account.")
    account.drop(body.space)
    account.log("forget", body.space, "Erased from the CLI")
    return {"forgotten": True}


# The showcase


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
