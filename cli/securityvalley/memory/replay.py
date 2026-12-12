"""Re-run remembered proofs against the live asset, without a model."""

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

import httpx

from .models import Finding, FindingStatus, ReplayCheck, next_status
from .store import AssetMemory


Outcome = Literal["vulnerable", "not_reproduced", "inconclusive", "skipped"]

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_MAX_BODY = 2_000_000


@dataclass
class RetestResult:
    finding: Finding
    outcome: Outcome
    evidence: str
    before: FindingStatus
    after: FindingStatus


def _in_scope(url: httpx.URL, base_url: str) -> bool:
    base = httpx.URL(base_url)
    return (url.scheme, url.host, url.port) == (base.scheme, base.host, base.port)


def run_check(
    check: ReplayCheck, base_url: str, client: httpx.Client, headers: dict[str, str]
) -> tuple[Outcome, str]:
    url = httpx.URL(base_url).join(check.path)
    # A check comes from memory, so it is data: it may never reach past the asset under test.
    if not _in_scope(url, base_url):
        return "skipped", "The remembered request points outside this asset."

    try:
        with client.stream(
            check.method,
            url,
            headers={**check.headers, **headers},
            content=check.body,
            follow_redirects=False,
        ) as response:
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) >= _MAX_BODY:
                    break
            status = response.status_code
            text = body.decode(response.encoding or "utf-8", errors="replace")
    except (httpx.HTTPError, LookupError) as e:
        return "inconclusive", f"The asset did not answer: {type(e).__name__}."

    seen = f"{check.method} {urlsplit(check.path).path} answered {status}"
    status_matches = check.expect_status is None or status == check.expect_status
    body_matches = not check.expect_contains or check.expect_contains in text
    if status_matches and body_matches:
        return "vulnerable", f"{seen} and the original proof still matches."
    # A missing page, throttling or a crash says nothing about whether the bug was fixed.
    if status in (404, 429) or status >= 500:
        return "inconclusive", f"{seen}, which does not show whether it was fixed."
    return "not_reproduced", f"{seen} and the original proof no longer matches."


def proof_holds(check: ReplayCheck, base_url: str) -> tuple[Outcome, str]:
    """Replay one new proof before it is trusted."""
    with httpx.Client(timeout=15.0) as client:
        return run_check(check, base_url, client, {})


def retest(
    memory: AssetMemory,
    *,
    headers: dict[str, str] | None = None,
    allow_writes: bool = False,
    client: httpx.Client | None = None,
) -> list[RetestResult]:
    """Replay every remembered proof and write what changed back to memory."""
    base_url = memory.asset.base_url
    if base_url is None:
        raise ValueError("Only web targets can be re-tested by replay.")

    headers = headers or {}
    http = client or httpx.Client(timeout=15.0)
    results = []
    try:
        for finding in memory.findings():
            before = finding.status
            if before in ("accepted_risk", "false_positive"):
                outcome: Outcome = "skipped"
                evidence = f"Your team marked this as {before.replace('_', ' ')}."
            elif finding.check is None:
                outcome = "skipped"
                evidence = "No replayable proof was saved. A scan can re-test it."
            elif finding.check.needs_auth and not headers:
                outcome, evidence = "skipped", "Needs a session. Pass it with --header."
            elif finding.check.method not in SAFE_METHODS and not allow_writes:
                outcome = "skipped"
                evidence = f"{finding.check.method} may change data. Pass --allow-writes to run it."
            else:
                outcome, evidence = run_check(finding.check, base_url, http, headers)

            after = before
            if outcome in ("vulnerable", "not_reproduced"):
                after = next_status(before, still_vulnerable=outcome == "vulnerable")
                memory.set_status(finding, after, evidence)
            results.append(RetestResult(finding, outcome, evidence, before, after))
    finally:
        if client is None:
            http.close()
    return results
