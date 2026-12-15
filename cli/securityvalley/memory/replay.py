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


def _route_is_gone(check: ReplayCheck, seen: str, *, asset_live: bool) -> tuple[Outcome, str]:
    """What a missing page means: a fix only when being there was the bug.

    The asset has to be serving as well, or an outage would read as a clean bill of health
    for every finding whose route had been removed.
    """
    if not check.gone_means_fixed:
        return "inconclusive", f"{seen}, which does not show whether it was fixed."
    if not asset_live:
        return "inconclusive", f"{seen}, but the asset did not answer, so it proves nothing."
    return "not_reproduced", f"{seen}: the route was removed and the asset is serving."


def asset_answers(base_url: str, client: httpx.Client) -> bool:
    """Whether the asset is up, before a missing page is read as a fix.

    Only an answer that shows an application is serving counts. A 404 or a 5xx at the root
    is what a misdeployed site and a dead CDN both look like, and reading those as "every
    removed route was fixed" would turn an outage into a clean report.
    """
    try:
        response = client.request("GET", base_url, follow_redirects=False)
    except (httpx.HTTPError, LookupError):
        return False
    return response.status_code < 400 or response.status_code in (401, 403)


def run_check(
    check: ReplayCheck,
    base_url: str,
    client: httpx.Client,
    headers: dict[str, str],
    *,
    asset_live: bool = False,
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
            # httpx joins repeated headers with ", ", so two values never equal the one we
            # expect. That is right: a browser refuses a duplicated allow-origin too.
            answered = {name.lower(): value for name, value in response.headers.items()}
    except (httpx.HTTPError, LookupError) as e:
        return "inconclusive", f"The asset did not answer: {type(e).__name__}."

    seen = f"{check.method} {urlsplit(check.path).path} answered {status}"
    status_matches = check.expect_status is None or status == check.expect_status
    body_matches = not check.expect_contains or check.expect_contains in text
    # Every expectation that was saved has to hold, not whichever one is easiest.
    headers_match = all(answered.get(name) == value for name, value in check.expect_headers.items())
    if status_matches and body_matches and headers_match:
        return "vulnerable", f"{seen} and the original proof still matches."
    # Throttling and a crash never say anything about whether the bug was fixed.
    if status == 429 or status >= 500:
        return "inconclusive", f"{seen}, which does not show whether it was fixed."
    if status in (404, 410):
        return _route_is_gone(check, seen, asset_live=asset_live)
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
        # Asked once per run, and only when a saved proof would read a missing page as a fix.
        live = any(
            finding.check and finding.check.gone_means_fixed for finding in memory.findings()
        ) and asset_answers(base_url, http)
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
                outcome, evidence = run_check(
                    finding.check, base_url, http, headers, asset_live=live
                )

            after = before
            if outcome in ("vulnerable", "not_reproduced"):
                after = next_status(before, still_vulnerable=outcome == "vulnerable")
                memory.set_status(finding, after, evidence)
            results.append(RetestResult(finding, outcome, evidence, before, after))
    finally:
        if client is None:
            http.close()
    return results
