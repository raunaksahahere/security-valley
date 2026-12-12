"""The memory console: one local page where a person sees and controls an asset's memory."""

import secrets
import webbrowser
from pathlib import Path
from typing import Annotated, Any, Literal

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from rich.console import Console
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .replay import retest
from .store import AssetMemory, MemoryUnavailableError


_PAGE = Path(__file__).with_name("console.html")
_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class TextBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class StatusBody(BaseModel):
    status: Literal["open", "accepted_risk", "false_positive"]
    note: str = Field(min_length=1, max_length=500)


class ForgetBody(BaseModel):
    confirm: str


def create_app(memory: AssetMemory, token: str) -> FastAPI:
    # Any site open in the browser can reach localhost. The token, sent as a header, is what
    # proves a request came from this page, and the host check stops DNS rebinding.
    def authorize(x_console_token: Annotated[str, Header()] = "") -> None:
        if not secrets.compare_digest(x_console_token.encode(), token.encode()):
            raise HTTPException(401, "Open the console with the link printed in your terminal.")

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    guard = [Depends(authorize)]

    @app.exception_handler(MemoryUnavailableError)
    def unavailable(_request: Request, error: MemoryUnavailableError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=502)

    @app.get("/")
    def page() -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        return HTMLResponse(
            _PAGE.read_text(encoding="utf-8").replace("{{nonce}}", nonce),
            headers={
                "Content-Security-Policy": _CSP.format(nonce=nonce),
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/state", dependencies=guard)
    def state() -> dict[str, Any]:
        return {
            "asset": memory.asset.identity,
            "can_retest": memory.asset.base_url is not None,
            "findings": [f.model_dump() for f in memory.findings()],
            "dead_ends": [d.model_dump() for d in memory.dead_ends()],
            "decisions": [d.model_dump() for d in memory.decisions()],
        }

    @app.get("/api/briefing", dependencies=guard)
    def briefing() -> dict[str, str]:
        return {"briefing": memory.briefing(f"Security assessment of {memory.asset.identity}")}

    @app.post("/api/ask", dependencies=guard)
    def ask(body: TextBody) -> dict[str, Any]:
        return memory.ask(body.text)

    @app.post("/api/decisions", dependencies=guard)
    def decide(body: TextBody) -> dict[str, Any]:
        return memory.decide(body.text).model_dump()

    @app.post("/api/decisions/{decision_id}/correct", dependencies=guard)
    def correct_decision(decision_id: str, body: TextBody) -> dict[str, Any]:
        decision = memory.correct_decision(decision_id, body.text)
        if decision is None:
            raise HTTPException(404, "That decision is no longer in memory.")
        return decision.model_dump()

    @app.post("/api/memories/{memory_id}/correct", dependencies=guard)
    def correct(memory_id: int, body: TextBody) -> dict[str, bool]:
        memory.correct(memory_id, body.text)
        return {"corrected": True}

    @app.post("/api/findings/{finding_id}/status", dependencies=guard)
    def set_status(finding_id: str, body: StatusBody) -> dict[str, Any]:
        finding = memory.finding(finding_id)
        if finding is None:
            raise HTTPException(404, "That finding is no longer in memory.")
        return memory.set_status(finding, body.status, body.note).model_dump()

    @app.post("/api/retest", dependencies=guard)
    def run_retest() -> list[dict[str, str]]:
        try:
            results = retest(memory)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return [
            {
                "id": r.finding.id,
                "outcome": r.outcome,
                "before": r.before,
                "after": r.after,
                "evidence": r.evidence,
            }
            for r in results
        ]

    @app.get("/api/export", dependencies=guard)
    def export() -> dict[str, Any]:
        return memory.export()

    @app.post("/api/forget", dependencies=guard)
    def forget(body: ForgetBody) -> dict[str, bool]:
        if body.confirm != memory.asset.identity:
            raise HTTPException(400, "Type the asset name exactly to erase its memory.")
        memory.forget()
        return {"forgotten": True}

    return app


def serve(memory: AssetMemory, port: int) -> None:
    token = secrets.token_urlsafe(24)
    # The token sits after the #, so it never reaches a server log or a referrer.
    url = f"http://127.0.0.1:{port}/#{token}"
    Console().print(f"Memory console: {url}\nPress Ctrl+C to stop.", soft_wrap=True)
    webbrowser.open(url)
    uvicorn.run(create_app(memory, token), host="127.0.0.1", port=port, log_level="warning")
