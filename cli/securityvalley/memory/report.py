"""An assessment report for one asset, built from what its memory holds.

It follows the usual VAPT deliverable: document control, an executive summary, scope and
method, a risk rating matrix with a findings index, one card per finding, a remediation
roadmap with a retest tracker, and appendices. Everything in it comes from what was recorded,
or is worked out from it by a fixed rule: a CVSS score only from a recorded vector, a CWE or
OWASP class only from an exact category, a fix window only from the severity. Nothing is
guessed. Every text may have come from a hostile target, so each format escapes it.

Formats: `build()` gives a dict (the JSON report), `to_markdown()` and `to_pdf()` render it.
"""

import hashlib
import json
import re
import shlex
from collections import Counter
from datetime import UTC, datetime
from importlib import metadata
from typing import Any
from xml.sax.saxutils import escape

from . import cvss
from .models import DeadEnd, Decision, Finding, ReplayCheck, _redact_all
from .store import AssetMemory


SCHEMA = "securityvalley.report/2"
SEVERITIES = ("critical", "high", "medium", "low", "info")
STATUSES = ("regressed", "open", "accepted_risk", "false_positive", "fixed")
UNRESOLVED = ("regressed", "open")
CLASSIFICATION = "Confidential. Restricted to the asset owner and the people they share it with."

STATUS_MEANING = {
    "open": "Confirmed and not yet fixed.",
    "regressed": "Was fixed, then confirmed again: the fix was lost.",
    "fixed": "Its proof no longer reproduces.",
    "accepted_risk": "The team chose to keep it; later assessments leave it alone.",
    "false_positive": "The team ruled it out.",
}
SEVERITY_MEANING = {
    "critical": "Immediate compromise, such as remote code execution or full data access.",
    "high": "Serious impact that needs a fix soon.",
    "medium": "Exploitable under some conditions.",
    "low": "A minor weakness or hardening gap.",
    "info": "An observation that gives context.",
}
# Security Valley's default windows, the common industry ones. A team can set its own.
FIX_WINDOW = {
    "critical": "0 to 72 hours",
    "high": "7 to 14 days",
    "medium": "30 days",
    "low": "60 to 90 days",
    "info": "No deadline",
}

# Only exact categories map to a CWE, so the report never guesses a weakness class.
_CWE = {
    "sql-injection": 89,
    "sqli": 89,
    "nosql-injection": 943,
    "xss": 79,
    "cross-site-scripting": 79,
    "stored-xss": 79,
    "reflected-xss": 79,
    "dom-xss": 79,
    "idor": 639,
    "bola": 639,
    "broken-object-level-authorization": 639,
    "broken-access-control": 285,
    "authorization": 285,
    "bfla": 285,
    "authentication-bypass": 287,
    "auth-bypass": 287,
    "authentication": 287,
    "ssrf": 918,
    "server-side-request-forgery": 918,
    "csrf": 352,
    "cross-site-request-forgery": 352,
    "path-traversal": 22,
    "directory-traversal": 22,
    "lfi": 22,
    "command-injection": 78,
    "os-command-injection": 78,
    "code-injection": 94,
    "ssti": 1336,
    "template-injection": 1336,
    "open-redirect": 601,
    "xxe": 611,
    "deserialization": 502,
    "insecure-deserialization": 502,
    "file-upload": 434,
    "insecure-file-upload": 434,
    "race-condition": 362,
    "jwt": 347,
    "mass-assignment": 915,
    "cors": 942,
    "cors-misconfiguration": 942,
    "password-reset-poisoning": 640,
    "oauth-redirect-uri": 601,
    "oauth-missing-state": 352,
    "prompt-injection": 1427,
    "prototype-pollution": 1321,
    "http-request-smuggling": 444,
    "clickjacking": 1021,
    "cswsh": 1385,
    "brute-force": 307,
    "session-fixation": 384,
    "weak-password-policy": 521,
    "excessive-data-exposure": 213,
    "graphql-introspection": 200,
    "information-disclosure": 200,
    "info-leak": 200,
    "sensitive-data-exposure": 200,
}

# The OWASP Top 10 (2021) class of a category, from the same exact names.
_OWASP = {
    **dict.fromkeys(
        (
            "idor",
            "bola",
            "broken-object-level-authorization",
            "broken-access-control",
            "authorization",
            "bfla",
            "path-traversal",
            "directory-traversal",
            "lfi",
            "csrf",
            "cross-site-request-forgery",
            "open-redirect",
            "oauth-redirect-uri",
            "oauth-missing-state",
            "graphql-introspection",
            "information-disclosure",
            "info-leak",
        ),
        "A01:2021 Broken Access Control",
    ),
    **dict.fromkeys(
        (
            "sql-injection",
            "sqli",
            "nosql-injection",
            "xss",
            "cross-site-scripting",
            "stored-xss",
            "reflected-xss",
            "dom-xss",
            "command-injection",
            "os-command-injection",
            "code-injection",
            "ssti",
            "template-injection",
        ),
        "A03:2021 Injection",
    ),
    **dict.fromkeys(
        (
            "business-logic",
            "file-upload",
            "insecure-file-upload",
            "http-request-smuggling",
            "clickjacking",
            "excessive-data-exposure",
        ),
        "A04:2021 Insecure Design",
    ),
    # OWASP lists CWE-942 under A05, not A01.
    **dict.fromkeys(("xxe", "cors", "cors-misconfiguration"), "A05:2021 Security Misconfiguration"),
    **dict.fromkeys(
        (
            "authentication-bypass",
            "auth-bypass",
            "authentication",
            "password-reset-poisoning",
            "brute-force",
            "session-fixation",
            "weak-password-policy",
        ),
        "A07:2021 Identification and Authentication Failures",
    ),
    **dict.fromkeys(
        ("deserialization", "insecure-deserialization", "mass-assignment"),
        "A08:2021 Software and Data Integrity Failures",
    ),
    **dict.fromkeys(
        ("ssrf", "server-side-request-forgery"), "A10:2021 Server-Side Request Forgery"
    ),
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _cwe(category: str) -> str:
    number = _CWE.get(_slug(category))
    return f"CWE-{number}" if number else ""


def _rank(value: str, order: tuple[str, ...]) -> int:
    return order.index(value) if value in order else len(order)


def _plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else many or word + 's'}"


def _source(run: str) -> str:
    """Who recorded an event, from the run name the memory kept."""
    if run.startswith("agent-"):
        return "coding agent over MCP"
    if run == "retest":
        return "securityvalley retest (replayed, no LLM)"
    if run == "console":
        return "a person, from the CLI"
    return f"assessment run {run}" if run else "not recorded"


def _curl(check: ReplayCheck, base_url: str | None) -> str:
    if not base_url:
        return ""
    parts = ["curl", "-i", "-X", check.method, base_url.rstrip("/") + check.path]
    for name, value in check.headers.items():
        parts += ["-H", f"{name}: {value}"]
    if check.needs_auth:
        parts += ["-H", "Cookie: <your session>"]
    if check.body is not None:
        parts += ["--data-raw", check.body]
    return " ".join(shlex.quote(part) for part in parts)


def _expects(check: ReplayCheck) -> str:
    parts = []
    if check.expect_status is not None:
        parts.append(f"has status {check.expect_status}")
    if check.expect_contains:
        parts.append(f"contains {json.dumps(check.expect_contains)}")
    return " and ".join(parts)


def _steps(check: ReplayCheck, base_url: str | None) -> list[str]:
    """Steps to reproduce, read off the recorded proof."""
    steps = []
    if check.needs_auth:
        steps.append(
            "Sign in to the application. The proof needs a session; its cookie was not stored."
        )
    where = (base_url.rstrip("/") + check.path) if base_url else check.path
    extra = [
        name
        for name, present in (("headers", check.headers), ("body", check.body is not None))
        if present
    ]
    steps.append(
        f"Send the request {check.method} {where}"
        + (f", with the {' and '.join(extra)} shown below" if extra else "")
    )
    steps.append(f"The finding is present when the response {_expects(check)}.")
    return steps


def _fixed_when(check: ReplayCheck) -> str:
    return (
        f"Fixed when a replay of {check.method} {check.path} no longer gets a response that "
        f"{_expects(check)}. "
        "A 404, a 429 or a server error proves nothing and is reported as inconclusive."
    )


def _retest_outcome(finding: Finding) -> str:
    if finding.status == "accepted_risk":
        return "Waived by the team"
    if finding.status == "false_positive":
        return "Ruled out by the team"
    replays = [e for e in finding.history if e.run == "retest"]
    if not replays:
        return "Not yet replayed"
    last = replays[-1]
    if last.status == "fixed":
        return f"Verified fixed on {last.at[:10]}"
    return f"Still present on {last.at[:10]}"


def _next_step(finding: Finding) -> str:
    latest = finding.history[-1].note
    if finding.status == "accepted_risk":
        return f"None while the risk stays accepted. Reason given: {latest or 'not recorded'}"
    if finding.status == "false_positive":
        return f"None. Reason given: {latest or 'not recorded'}"
    if finding.check is None:
        return "No replayable proof was saved: re-test it with a scan."
    replay = "securityvalley retest" + (
        " with a session (--header)" if finding.check.needs_auth else ""
    )
    if finding.status == "fixed":
        return f"Keep it in the release checks: {replay} flags it if it comes back."
    return f"Fix it, then confirm with {replay}."


def _finding(finding: Finding, base_url: str | None) -> dict[str, Any]:
    first, last = finding.history[0], finding.history[-1]
    severity = finding.severity.lower()
    proof = None
    if finding.check is not None:
        proof = {
            **finding.check.model_dump(),
            "url": (base_url.rstrip("/") + finding.check.path) if base_url else None,
            "curl": _curl(finding.check, base_url),
            "steps": _steps(finding.check, base_url),
            "fixed_when": _fixed_when(finding.check),
        }
    score = cvss.score(finding.cvss) if finding.cvss else None
    return {
        "id": finding.id,
        "title": finding.title,
        "severity": severity,
        "status": finding.status,
        "category": finding.category,
        "cwe": _cwe(finding.category),
        "owasp": _OWASP.get(_slug(finding.category), ""),
        "cvss": {
            "range": cvss.RANGES.get(severity, ""),
            "vector": finding.cvss or None,
            "score": score,
            "rating": cvss.rating(score) if score is not None else None,
        },
        "fix_window": FIX_WINDOW.get(severity) if finding.status in UNRESOLVED else None,
        "endpoint": finding.endpoint,
        "first_recorded": first.at,
        "last_changed": last.at,
        "last_checked_by": _source(last.run),
        "last_evidence": last.note,
        "retest_outcome": _retest_outcome(finding),
        "next_step": _next_step(finding),
        "replayable": proof is not None,
        "details": finding.details,
        "impact": finding.impact,
        "remediation": finding.remediation,
        "proof": proof,
        "history": [
            {"at": e.at, "status": e.status, "by": _source(e.run), "run": e.run, "note": e.note}
            for e in finding.history
        ],
    }


def _dead_end(dead_end: DeadEnd) -> dict[str, Any]:
    return {
        **dead_end.model_dump(include={"id", "area", "attempted", "reason", "retry_when", "at"}),
        "by": _source(dead_end.run),
    }


def _decision(decision: Decision) -> dict[str, Any]:
    return decision.model_dump(include={"id", "text", "at"})


def _summary(findings: list[dict[str, Any]]) -> dict[str, Any]:
    matrix = {s: dict.fromkeys(STATUSES, 0) for s in (*SEVERITIES, "other")}
    for f in findings:
        row = f["severity"] if f["severity"] in SEVERITIES else "other"
        matrix[row][f["status"]] += 1
    totals = {status: sum(row[status] for row in matrix.values()) for status in STATUSES}
    unresolved = [f for f in findings if f["status"] in UNRESOLVED]
    if unresolved:
        worst = min(unresolved, key=lambda f: _rank(f["severity"], SEVERITIES))["severity"]
        posture = (
            f"{_plural(len(unresolved), 'unresolved finding')} "
            f"({totals['regressed']} regressed, {totals['open']} open). "
            f"Highest unresolved severity: {worst}."
        )
        overall = f"{worst.capitalize()} risk"
    else:
        posture = "No unresolved findings are recorded."
        overall = "No unresolved findings"
    return {"posture": posture, "overall_risk": overall, "matrix": matrix, "totals": totals}


_CHANGE = {
    "fixed": "fixed",
    "regressed": "regressed",
    "open": "reopened",
    "accepted_risk": "accepted as risk",
    "false_positive": "ruled out",
}


def _timeline(findings: list[dict[str, Any]], dead_ends: list[dict[str, Any]]) -> list[dict]:
    """What happened, by day and by who did it, in order: the assessment's revision history."""
    events: list[tuple[str, str, str]] = []
    for f in findings:
        before = None
        for e in f["history"]:
            if before is None:
                what = "confirmed"
            elif e["status"] == before:
                what = "still present" if before in UNRESOLVED else "seen again"
            else:
                what = _CHANGE[e["status"]]
            events.append((e["at"], e["by"], what))
            before = e["status"]
    events += [(d["at"], d["by"], "dead end recorded") for d in dead_ends]
    # One row per day and per source, in the order each first acted that day.
    rows: dict[tuple[str, str], Counter[str]] = {}
    for at, by, what in sorted(events, key=lambda e: e[0]):
        rows.setdefault((at[:10], by), Counter())[what] += 1
    return [
        {
            "day": day,
            "by": by,
            "what": ", ".join(
                f"{n} {what}"
                if what != "dead end recorded"
                else _plural(n, "dead end") + " recorded"
                for what, n in counts.items()
            ),
        }
        for (day, by), counts in rows.items()
    ]


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())[:120]


def build(
    memory: AssetMemory,
    generated_at: str | None = None,
    engagement: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The report as plain data. Its content hash covers everything but the hash and time.

    `engagement` holds who the report is for and who wrote and reviewed it: client,
    prepared_by and reviewed_by. Each is optional and shown as given.
    """
    asset = memory.asset
    findings = [_finding(f, asset.base_url) for f in memory.findings()]
    # Highest severity first, as clients expect; within one, what still needs work first.
    findings.sort(
        key=lambda f: (
            _rank(f["severity"], SEVERITIES),
            _rank(f["status"], STATUSES),
            f["first_recorded"],
        )
    )
    for n, f in enumerate(findings, 1):
        f["ref"] = f"SV-{n:02d}"
    dead_ends = sorted((_dead_end(d) for d in memory.dead_ends()), key=lambda d: d["at"])
    decisions = sorted((_decision(d) for d in memory.decisions()), key=lambda d: d["at"])
    times = [e["at"] for f in findings for e in f["history"]]
    times += [d["at"] for d in dead_ends] + [d["at"] for d in decisions]
    endpoints = sorted(
        {f["endpoint"] for f in findings if f["endpoint"]} | {d["area"] for d in dead_ends}
    )
    sources = Counter(e["by"] for f in findings for e in f["history"])
    sources.update(d["by"] for d in dead_ends)
    given = engagement or {}
    # Records saved before a redaction rule existed are cleaned on the way out too.
    body: dict[str, Any] = _redact_all(
        {
            "schema": SCHEMA,
            "asset": {"identity": asset.identity, "kind": asset.kind, "base_url": asset.base_url},
            "engagement": {
                key: _clean(given.get(key)) for key in ("client", "prepared_by", "reviewed_by")
            },
            "classification": CLASSIFICATION,
            "period": {"first": min(times, default=None), "last": max(times, default=None)},
            "summary": _summary(findings),
            "scope": {
                "endpoints": endpoints,
                "sessions_needed": sum(
                    1 for f in findings if f["proof"] and f["proof"]["needs_auth"]
                ),
                "replays": sources.get(_source("retest"), 0),
                "sources": dict(sources.most_common()),
            },
            "findings": findings,
            "dead_ends": dead_ends,
            "decisions": decisions,
            "history": _timeline(findings, dead_ends),
        }
    )
    stamp = generated_at or datetime.now(UTC).isoformat(timespec="seconds")
    try:
        version = metadata.version("securityvalley")
    except metadata.PackageNotFoundError:  # the API server runs the memory package alone
        version = ""
    return _seal(body, stamp, version)


_SEAL = ("report_id", "document_id", "content_sha256", "generated_at", "tool_version")


def _digest(body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _seal(body: dict[str, Any], stamp: str, version: str) -> dict[str, Any]:
    digest = _digest(body)
    return {
        "report_id": digest[:16],
        "document_id": f"SV-{stamp[:4]}-{digest[:8].upper()}",
        "content_sha256": digest,
        "generated_at": stamp,
        "tool_version": version,
        **body,
    }


def sealed(report: Any) -> bool:
    """Whether a report is unchanged since it was made: its hash still matches what it says."""
    if not isinstance(report, dict) or not isinstance(report.get("content_sha256"), str):
        return False
    try:
        digest = _digest({key: value for key, value in report.items() if key not in _SEAL})
    except (TypeError, ValueError):
        return False
    return report["content_sha256"] == digest and report.get("report_id") == digest[:16]


def with_engagement(report: dict[str, Any], engagement: dict[str, str]) -> dict[str, Any]:
    """The same report for a different client or author, with its hash worked out again."""
    body = {key: value for key, value in report.items() if key not in _SEAL}
    body["engagement"] = {
        key: _clean(engagement.get(key)) for key in ("client", "prepared_by", "reviewed_by")
    }
    return _seal(_redact_all(body), report["generated_at"], report["tool_version"])


def filename(report: dict[str, Any], extension: str) -> str:
    name = _slug(report["asset"]["identity"])[:60] or "asset"
    return f"security-valley-{name}-{report['generated_at'][:10]}.{extension}"


def _day(stamp: str | None) -> str:
    return stamp.replace("T", " ")[:16] + " UTC" if stamp else "none"


def _label(value: str) -> str:
    return value.replace("_", " ")


def _cvss_text(f: dict[str, Any]) -> str:
    c = f["cvss"]
    if c["score"] is not None:
        return f"{c['score']:.1f} ({c['rating']})"
    return f"Range {c['range']}" if c["range"] else "not scored"


def executive(report: dict[str, Any]) -> list[str]:
    """The executive summary, in plain sentences built only from the records."""
    asset, summary, findings = report["asset"], report["summary"], report["findings"]
    period = report["period"]
    out = [
        f"Security Valley assessed {asset['identity']}, a {_label(asset['kind'])}, "
        f"from {(period['first'] or '')[:10] or 'no recorded date'} to "
        f"{(period['last'] or '')[:10] or 'no recorded date'}. {summary['posture']} "
        f"Overall rating: {summary['overall_risk'].lower()}."
    ]
    unresolved = [f for f in findings if f["status"] in UNRESOLVED]
    if unresolved:
        top = unresolved[0]
        where = f" at {top['endpoint']}" if top["endpoint"] else ""
        sentence = (
            f"The most serious unresolved issue is {top['ref']}, {top['title']}{where} "
            f"({top['severity']}, {_label(top['status'])}), to fix within "
            f"{FIX_WINDOW.get(top['severity'], 'the agreed time')}."
        )
        if top["impact"]:
            sentence += f" Recorded impact: {' '.join(top['impact'].split())}"
        out.append(sentence)
    for f in findings:
        if f["status"] != "regressed":
            continue
        fixed = [e["at"][:10] for e in f["history"] if e["status"] == "fixed"]
        back = [e["at"][:10] for e in f["history"] if e["status"] == "regressed"]
        out.append(
            f"{f['ref']}, {f['title']}, was fixed on {fixed[-1] if fixed else 'an earlier date'} "
            f"and found again on {back[0] if back else 'a later date'}: the fix was lost. "
            "Keep its proof in the release checks with securityvalley retest."
        )
    accepted = [f["ref"] for f in findings if f["status"] == "accepted_risk"]
    fixed = [f["ref"] for f in findings if f["status"] == "fixed"]
    tail = []
    if fixed:
        tail.append(f"{_plural(len(fixed), 'finding')} verified fixed ({', '.join(fixed)})")
    if accepted:
        tail.append(f"{_plural(len(accepted), 'accepted risk')} ({', '.join(accepted)})")
    if report["dead_ends"]:
        tail.append(f"{_plural(len(report['dead_ends']), 'area')} tested that held up")
    if tail:
        out.append("Also recorded: " + "; ".join(tail) + ".")
    return out


def method(report: dict[str, Any]) -> list[str]:
    """How the assessment was done, from who recorded what."""
    sources = report["scope"]["sources"]
    testers = [s for s in sources if s not in (_source("retest"), _source("console"))]
    out = [
        "Recall: each assessment starts from what Security Valley remembers about the asset "
        "(findings, dead ends and team decisions), so settled work is not repeated."
    ]
    if testers:
        out.append(
            f"Testing and confirmation by {', '.join(testers)}. Each finding is saved with one "
            "harmless request that proves it, and secrets are removed before anything is stored."
        )
    if report["scope"]["replays"]:
        out.append(
            f"Replay: securityvalley retest re-sent the saved proofs "
            f"{_plural(report['scope']['replays'], 'time')} with no AI, and set each status from "
            "the response alone."
        )
    if sources.get(_source("console")):
        out.append(
            f"Team input: {_plural(sources[_source('console')], 'status')} set by a person, "
            "which later assessments respect."
        )
    return out


def _tool(report: dict[str, Any]) -> str:
    return " ".join(x for x in ("Security Valley", report["tool_version"]) if x)


def _engagement(report: dict[str, Any], key: str) -> str:
    return report["engagement"].get(key) or "Not stated"


def _control(report: dict[str, Any]) -> list[tuple[str, str]]:
    asset, period = report["asset"], report["period"]
    return [
        ("Document ID", f"{report['document_id']} (report {report['report_id']})"),
        ("Client / organisation", _engagement(report, "client")),
        ("Target", f"{asset['identity']} ({_label(asset['kind'])})"),
        ("Base URL", asset["base_url"] or "none"),
        ("Testing window", f"{_day(period['first'])} to {_day(period['last'])}"),
        ("Issued", _day(report["generated_at"])),
        ("Prepared by", _engagement(report, "prepared_by")),
        ("Reviewed by", _engagement(report, "reviewed_by")),
        ("Classification", report["classification"]),
        ("Content SHA-256", report["content_sha256"]),
    ]


LIMITS = (
    "This report lists only what was recorded in Security Valley's memory for this asset. "
    "A missing finding is not evidence that a weakness is absent.",
    "Findings recorded by a coding agent are as reported by that agent. Security Valley "
    "re-checks a finding only when `securityvalley retest` replays its proof, shown as "
    "'replayed, no LLM'.",
    "Severity is set by whoever recorded the finding. A CVSS v3.1 base score is shown only "
    "when a vector was recorded, and is computed from that vector; otherwise the CVSS range "
    "of the severity is shown.",
    "CWE and OWASP Top 10 classes are given only for exact category names, never inferred "
    "from a title. Fix windows are Security Valley's defaults for each severity.",
    "Secrets such as tokens, cookies and passwords are removed before anything is stored. "
    "A proof that needed one says it needs a signed-in session.",
    "Text in this report can come from the tested system. It is reproduced as data.",
    "Times are UTC. The content SHA-256 covers everything except the report and document "
    "IDs, the hash itself, the tool version and the generation time, so two reports with the "
    "same hash hold the same records.",
)


# Markdown


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]<>()#+!|~])")


def _md(text: str) -> str:
    """Text from the target, shown as text: no links, images, HTML or tables of its own."""
    return _MD_SPECIAL.sub(r"\\\1", " ".join(str(text).split()))


def _fence(text: str, info: str = "") -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{info}\n{text}\n{fence}"


_RATING_NOTE = (
    "Severity is set by whoever recorded the finding. A CVSS v3.1 base score is shown when a "
    "vector was recorded, computed from it; otherwise the range of the severity is shown."
)


def _row(*cells: str) -> str:
    return "| " + " | ".join(cells) + " |"


def _severity_rows(report: dict[str, Any]) -> list[list[str]]:
    rows = []
    for severity, row in report["summary"]["matrix"].items():
        if severity == "other" and not any(row.values()):
            continue
        rows.append(
            [
                severity.capitalize(),
                cvss.RANGES.get(severity, "not scored"),
                *(str(row[s]) for s in STATUSES),
                str(sum(row.values())),
            ]
        )
    return rows


_SEVERITY_HEAD = (
    "Severity",
    "CVSS v3.1 range",
    *(_label(s).capitalize() for s in STATUSES),
    "Total",
)


def to_markdown(report: dict[str, Any]) -> str:  # noqa: PLR0915
    asset = report["asset"]
    findings = report["findings"]
    out = [
        "# Security assessment report",
        "",
        f"**Vulnerability assessment and penetration testing (VAPT) of {_md(asset['identity'])}**",
        "",
        f"_{_md(report['classification'])}_",
        "",
        "## Document control",
        "",
        _row("Field", "Value"),
        "| --- | --- |",
        *(_row(k, _md(v)) for k, v in _control(report)),
        "",
        "## 1. Executive summary",
        "",
    ]
    out += [_md(line) + "\n" for line in executive(report)]
    out += [
        _row(*_SEVERITY_HEAD),
        "| --- | --- |" + " ---: |" * (len(STATUSES) + 1),
        *(_row(*r) for r in _severity_rows(report)),
        "",
    ]
    if report["dead_ends"]:
        out += ["**What held up**", ""]
        out += [f"- {_md(d['area'])}: {_md(d['reason'])}" for d in report["dead_ends"]]
        out.append("")

    out += ["## 2. Scope, rules of engagement and method", ""]
    sessions = report["scope"]["sessions_needed"]
    out += [
        _row("Asset", "Target", "Type", "Access used", "Status"),
        "| --- | --- | --- | --- | --- |",
        _row(
            "AST-01",
            _md(asset["base_url"] or asset["identity"]),
            _label(asset["kind"]),
            f"Signed-in session for {_plural(sessions, 'proof')}" if sessions else "No sign-in",
            "In scope",
        ),
        "",
        "**Endpoints examined**",
        "",
    ]
    out += [f"- {_md(e)}" for e in report["scope"]["endpoints"]] or ["- None recorded"]
    out += ["", "**Rules and exclusions set by the team**", ""]
    if report["decisions"]:
        out += [f"- `{d['id']}` ({d['at'][:10]}): {_md(d['text'])}" for d in report["decisions"]]
    else:
        out.append("- No team decisions are recorded.")
    out += ["", "**Method**", ""]
    out += [f"- {_md(line)}" for line in method(report)]
    out += ["", "Limits of this report are listed in appendix C.", ""]

    out += [
        "## 3. Risk rating and findings index",
        "",
        _RATING_NOTE,
        "",
        _row("Ref", "ID", "Finding", "Severity", "CVSS", "CWE / OWASP", "Status"),
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    out += [
        _row(
            f["ref"],
            f"`{f['id']}`",
            _md(f["title"]),
            f["severity"],
            _cvss_text(f),
            " · ".join(x for x in (f["cwe"], f["owasp"]) if x) or "not mapped",
            f"**{_label(f['status'])}**",
        )
        for f in findings
    ] or ["| No findings are recorded. | | | | | | |"]
    out.append("")

    out += ["## 4. Detailed findings", ""]
    if not findings:
        out.append("No findings are recorded.")
    for f in findings:
        c = f["cvss"]
        out += [
            f"### {f['ref']} {_md(f['title'])}",
            "",
            _row("Field", "Value"),
            "| --- | --- |",
            _row("ID", f"`{f['id']}`"),
            _row("Status", f"**{_label(f['status'])}**"),
            _row("Severity / CVSS", f"{f['severity']} · {_cvss_text(f)}"),
            _row("CVSS vector", f"`{c['vector']}`" if c["vector"] else "not recorded"),
            _row("Affected", f"AST-01 · {_md(f['endpoint'] or 'endpoint not recorded')}"),
            _row(
                "Classification", " · ".join(x for x in (f["cwe"], f["owasp"]) if x) or "not mapped"
            ),
            _row("Fix within", f["fix_window"] or "not applicable"),
            _row("First recorded", _day(f["first_recorded"])),
            _row(
                "Last status change", f"{_day(f['last_changed'])}, by {_md(f['last_checked_by'])}"
            ),
            "",
        ]
        for title, text in (
            ("Description and root cause", f["details"]),
            ("Impact", f["impact"]),
        ):
            out += [f"**{title}**", ""]
            out += [_fence(text, "text") if text else "_Not recorded._", ""]
        if f["proof"]:
            p = f["proof"]
            out += ["**Steps to reproduce**", ""]
            out += [f"{n}. {_md(step)}" for n, step in enumerate(p["steps"], 1)]
            out += [
                "",
                _fence(
                    p["curl"] or f"{p['method']} {p['path']}\n\n{p['body'] or ''}".strip(), "bash"
                ),
                "",
            ]
        else:
            out += ["**Steps to reproduce**", "", "_No replayable proof was saved._", ""]
        out += ["**Remediation**", ""]
        out += [_fence(f["remediation"], "text") if f["remediation"] else "_Not recorded._", ""]
        if f["proof"]:
            out += [f"**Verification:** {_md(f['proof']['fixed_when'])}", ""]
        out += ["**Status history**", "", _row("When (UTC)", "Status", "By", "Evidence")]
        out.append("| --- | --- | --- | --- |")
        out += [
            _row(_day(e["at"])[:-4], _label(e["status"]), _md(e["by"]), _md(e["note"]) or " ")
            for e in f["history"]
        ]
        out.append("")

    out += [
        "## 5. Remediation roadmap and retest tracker",
        "",
        _row("Fix within", "Severity", "Unresolved findings"),
        "| --- | --- | --- |",
    ]
    for severity in SEVERITIES:
        refs = [
            f["ref"] for f in findings if f["severity"] == severity and f["status"] in UNRESOLVED
        ]
        out.append(_row(FIX_WINDOW[severity], severity.capitalize(), ", ".join(refs) or "none"))
    out += [
        "",
        _row("Ref", "Status", "Retest outcome", "Next step"),
        "| --- | --- | --- | --- |",
    ]
    out += [
        _row(f["ref"], _label(f["status"]), _md(f["retest_outcome"]), _md(f["next_step"]))
        for f in findings
    ]
    out.append("")

    out += ["## 6. Tested and not vulnerable", ""]
    if report["dead_ends"]:
        out += [_row("Area", "Attempted", "Why it failed", "Retry when", "Recorded")]
        out.append("| --- | --- | --- | --- | --- |")
        out += [
            _row(
                _md(d["area"]),
                _md(d["attempted"]),
                _md(d["reason"]),
                _md(d["retry_when"]) or " ",
                d["at"][:10],
            )
            for d in report["dead_ends"]
        ]
    else:
        out.append("No dead ends are recorded.")
    out += ["", "## 7. Assessment history", "", _row("Day", "By", "What happened")]
    out.append("| --- | --- | --- |")
    out += [_row(h["day"], _md(h["by"]), _md(h["what"])) for h in report["history"]]

    out += [
        "",
        "## Appendix A. Definitions",
        "",
        _row("Severity", "Meaning", "CVSS v3.1 range", "Fix within"),
        "| --- | --- | --- | --- |",
    ]
    out += [_row(s, SEVERITY_MEANING[s], cvss.RANGES[s], FIX_WINDOW[s]) for s in SEVERITIES]
    out += ["", _row("Status", "Meaning"), "| --- | --- |"]
    out += [_row(_label(s), STATUS_MEANING[s]) for s in STATUSES]
    out += ["", "## Appendix B. Tools and sources", ""]
    out.append(f"- {_md(_tool(report))} (report format `{report['schema']}`)")
    out += [
        f"- {_md(by)}: {_plural(n, 'recorded event')}"
        for by, n in report["scope"]["sources"].items()
    ]
    out += ["", "## Appendix C. Limits", ""]
    out += [f"- {line}" for line in LIMITS]
    out.append("")
    return "\n".join(out)


# PDF


def _wrap(text: str, width: int = 98) -> str:
    """Wrap code and commands at spaces, keeping each line's indent."""
    import textwrap

    lines = []
    for raw in str(text).splitlines() or [""]:
        indent = raw[: len(raw) - len(raw.lstrip())]
        lines += textwrap.wrap(
            raw, width, subsequent_indent=indent + "  ", break_on_hyphens=False
        ) or [""]
    return "\n".join(lines)


def to_pdf(report: dict[str, Any]) -> bytes:  # noqa: PLR0912, PLR0915
    """The same content as the Markdown report, laid out for printing and sharing."""
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        PageBreak,
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    ink, muted, line = (
        colors.HexColor("#1c1c1d"),
        colors.HexColor("#5c5955"),
        colors.HexColor("#d9d3ca"),
    )
    accent = colors.HexColor("#c4500d")
    paper = colors.HexColor("#f6f3ee")
    tint = {
        "regressed": colors.HexColor("#b42318"),
        "open": colors.HexColor("#d92d20"),
        "fixed": colors.HexColor("#067647"),
        "accepted_risk": colors.HexColor("#b54708"),
        "false_positive": colors.HexColor("#667085"),
    }
    shade = {
        "critical": colors.HexColor("#7a1010"),
        "high": colors.HexColor("#c4320a"),
        "medium": colors.HexColor("#b54708"),
        "low": colors.HexColor("#3b6e8f"),
        "info": colors.HexColor("#667085"),
    }
    base = ParagraphStyle(
        "base", fontName="Helvetica", fontSize=9, leading=12.5, textColor=ink, alignment=TA_LEFT
    )
    small = ParagraphStyle("small", parent=base, fontSize=8, leading=10.5, textColor=muted)
    kicker = ParagraphStyle(
        "kicker", parent=small, textColor=accent, fontName="Helvetica-Bold", fontSize=7.8
    )
    h1 = ParagraphStyle(
        "h1", parent=base, fontName="Helvetica-Bold", fontSize=22, leading=26, spaceAfter=2 * mm
    )
    h2 = ParagraphStyle(
        "h2",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        spaceBefore=6 * mm,
        spaceAfter=2.5 * mm,
    )
    h3 = ParagraphStyle(
        "h3",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13.5,
        spaceBefore=5 * mm,
        spaceAfter=2 * mm,
    )
    label = ParagraphStyle(
        "label",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=8.5,
        spaceBefore=2.5 * mm,
        spaceAfter=1 * mm,
    )
    code = ParagraphStyle(
        "code",
        parent=base,
        fontName="Courier",
        fontSize=7.6,
        leading=9.6,
        backColor=colors.HexColor("#f4f1ec"),
        borderPadding=(5, 5, 5, 5),
        spaceBefore=1.5 * mm,
        spaceAfter=2.5 * mm,
    )

    def p(text: str, style: ParagraphStyle = base) -> Paragraph:
        return Paragraph(escape(str(text)), style)

    def prose(text: str) -> Paragraph:
        return Paragraph(escape(str(text).strip()).replace("\n", "<br/>"), base)

    def grid(rows: list[list[Any]], widths: list[float], header: bool = True) -> Table:
        table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]
        if header:
            style += [("LINEBELOW", (0, 0), (-1, 0), 1, ink)]
        table.setStyle(TableStyle(style))
        return table

    def cell(text: str, bold: bool = False, color: Any = None, size: float = 8.3) -> Paragraph:
        style = ParagraphStyle(
            "cell",
            parent=base,
            fontSize=size,
            leading=size + 2.5,
            fontName="Helvetica-Bold" if bold else "Helvetica",
            textColor=color or ink,
        )
        return Paragraph(escape(str(text)), style)

    def head(*names: str) -> list[Paragraph]:
        return [cell(n, bold=True) for n in names]

    asset, summary, findings = report["asset"], report["summary"], report["findings"]
    width = A4[0] - 36 * mm
    unresolved_by = {
        s: sum(1 for f in findings if f["severity"] == s and f["status"] in UNRESOLVED)
        for s in SEVERITIES
    }

    # Cover: title and document control
    story: list[Any] = [
        p("SECURITY VALLEY · VULNERABILITY ASSESSMENT AND PENETRATION TESTING", kicker),
        Spacer(1, 3 * mm),
        p("Security assessment report", h1),
        p(
            asset["identity"],
            ParagraphStyle("sub", parent=base, fontSize=12, leading=15, textColor=muted),
        ),
        Spacer(1, 2 * mm),
        p(report["classification"], ParagraphStyle("cls", parent=small, textColor=accent)),
        Spacer(1, 5 * mm),
        p("Document control", label),
        grid(
            [[cell(k, bold=True), cell(v)] for k, v in _control(report)],
            [40 * mm, width - 40 * mm],
            header=False,
        ),
        Spacer(1, 6 * mm),
    ]
    cards = Table(
        [
            [
                cell(str(unresolved_by[s]), bold=True, color=colors.white, size=18)
                for s in SEVERITIES
            ],
            [
                cell(f"{s.upper()} UNRESOLVED", bold=True, color=colors.white, size=6.8)
                for s in SEVERITIES
            ],
            [cell(f"CVSS {cvss.RANGES[s]}", color=colors.white, size=6.8) for s in SEVERITIES],
        ],
        colWidths=[width / 5] * 5,
    )
    card_style = [
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ("LINEAFTER", (0, 0), (-2, -1), 3, colors.white),
    ]
    for n, s in enumerate(SEVERITIES):
        card_style.append(
            (
                "BACKGROUND",
                (n, 0),
                (n, -1),
                shade[s] if unresolved_by[s] else colors.HexColor("#b8b4ae"),
            )
        )
    cards.setStyle(TableStyle(card_style))
    story += [
        p(
            f"Overall rating: {summary['overall_risk']}",
            ParagraphStyle(
                "overall", parent=base, fontName="Helvetica-Bold", fontSize=11, leading=14
            ),
        ),
        Spacer(1, 2 * mm),
        cards,
        PageBreak(),
    ]

    # 1. Executive summary
    story.append(p("1. Executive summary", h2))
    for sentence in executive(report):
        story += [prose(sentence), Spacer(1, 1.8 * mm)]
    severity_head = [cell(h, bold=True) for h in _SEVERITY_HEAD]

    def count(value: str, status: str) -> Paragraph:
        hot = value != "0" and status in UNRESOLVED
        return cell(value, bold=hot, color=tint[status] if hot else None)

    rows = [severity_head]
    rows += [
        [cell(r[0], bold=True), cell(r[1])]
        + [count(v, s) for v, s in zip(r[2:-1], STATUSES, strict=True)]
        + [cell(r[-1], bold=True)]
        for r in _severity_rows(report)
    ]
    story += [
        Spacer(1, 1 * mm),
        grid(
            rows,
            [22 * mm, 24 * mm] + [(width - 60 * mm) / len(STATUSES)] * len(STATUSES) + [14 * mm],
        ),
    ]
    if report["dead_ends"]:
        story.append(p("What held up", label))
        story += [
            p(f"• {d['area']}: {d['reason']}", ParagraphStyle("b", parent=base, leftIndent=3 * mm))
            for d in report["dead_ends"]
        ]

    # 2. Scope
    sessions = report["scope"]["sessions_needed"]
    story += [
        p("2. Scope, rules of engagement and method", h2),
        grid(
            [
                head("Asset", "Target", "Type", "Access used", "Status"),
                [
                    cell("AST-01"),
                    cell(asset["base_url"] or asset["identity"]),
                    cell(_label(asset["kind"])),
                    cell(
                        f"Signed-in session for {_plural(sessions, 'proof')}"
                        if sessions
                        else "No sign-in"
                    ),
                    cell("In scope", bold=True, color=tint["fixed"]),
                ],
            ],
            [16 * mm, 52 * mm, 30 * mm, width - 122 * mm, 24 * mm],
        ),
        p("Endpoints examined", label),
        p(" · ".join(report["scope"]["endpoints"]) or "None recorded"),
        p("Rules and exclusions set by the team", label),
    ]
    if report["decisions"]:
        story.append(
            grid(
                [head("ID", "Date", "Decision")]
                + [
                    [cell(d["id"]), cell(d["at"][:10]), cell(d["text"])]
                    for d in report["decisions"]
                ],
                [26 * mm, 22 * mm, width - 48 * mm],
            )
        )
    else:
        story.append(p("No team decisions are recorded."))
    story.append(p("Method", label))
    story += [
        p(f"• {line}", ParagraphStyle("m", parent=base, leftIndent=3 * mm, spaceAfter=1 * mm))
        for line in method(report)
    ]
    story.append(p("The limits of this report are listed in appendix C.", small))

    # 3. Index
    index: list[Any] = [
        p("3. Risk rating and findings index", h2),
        p(_RATING_NOTE, small),
        Spacer(1, 2 * mm),
    ]
    if findings:
        rows = [head("Ref", "Finding", "Severity", "CVSS", "CWE / OWASP", "Status")]
        rows += [
            [
                cell(f["ref"], bold=True),
                cell(f["title"]),
                cell(f["severity"].capitalize(), bold=True, color=shade.get(f["severity"])),
                cell(_cvss_text(f)),
                cell(" · ".join(x for x in (f["cwe"], f["owasp"]) if x) or "not mapped"),
                cell(_label(f["status"]), bold=True, color=tint.get(f["status"])),
            ]
            for f in findings
        ]
        index.append(grid(rows, [14 * mm, 52 * mm, 18 * mm, 24 * mm, width - 136 * mm, 28 * mm]))
    else:
        index.append(p("No findings are recorded."))
    story.append(KeepTogether(index))

    # 4. Findings
    story.append(p("4. Detailed findings", h2))
    for f in findings:
        c = f["cvss"]
        facts = [
            ("ID", f["id"], "Status", _label(f["status"])),
            (
                "Severity / CVSS",
                f"{f['severity'].capitalize()} · {_cvss_text(f)}",
                "CVSS vector",
                c["vector"] or "not recorded",
            ),
            (
                "Affected",
                f"AST-01 · {f['endpoint'] or 'not recorded'}",
                "Classification",
                " · ".join(x for x in (f["cwe"], f["owasp"]) if x) or "not mapped",
            ),
            (
                "Fix within",
                f["fix_window"] or "not applicable",
                "Last change",
                f"{_day(f['last_changed'])}, {f['last_checked_by']}",
            ),
        ]
        rows = [
            [
                cell(a, bold=True),
                cell(
                    b,
                    bold=a == "Severity / CVSS",
                    color=shade.get(f["severity"]) if a == "Severity / CVSS" else None,
                ),
                cell(k, bold=True),
                cell(v, bold=k == "Status", color=tint.get(f["status"]) if k == "Status" else None),
            ]
            for a, b, k, v in facts
        ]
        facts_table = grid(
            rows, [27 * mm, width / 2 - 27 * mm, 25 * mm, width / 2 - 25 * mm], header=False
        )
        facts_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), paper)]))
        story.append(KeepTogether([p(f"{f['ref']}  {f['title']}", h3), facts_table]))
        story += [
            p("Description and root cause", label),
            prose(f["details"]) if f["details"] else p("Not recorded.", small),
        ]
        story += [
            p("Impact", label),
            prose(f["impact"]) if f["impact"] else p("Not recorded.", small),
        ]
        story.append(p("Steps to reproduce", label))
        if f["proof"]:
            pr = f["proof"]
            story += [
                p(f"{n}. {step}", ParagraphStyle("s", parent=base, leftIndent=3 * mm))
                for n, step in enumerate(pr["steps"], 1)
            ]
            story.append(
                Preformatted(
                    _wrap(pr["curl"] or f"{pr['method']} {pr['path']}\n{pr['body'] or ''}"), code
                )
            )
        else:
            story.append(p("No replayable proof was saved.", small))
        story.append(p("Remediation", label))
        story.append(
            Preformatted(_wrap(f["remediation"]), code)
            if f["remediation"]
            else p("Not recorded.", small)
        )
        if f["proof"]:
            story += [p("Verification", label), p(f["proof"]["fixed_when"])]
        history = [head("When (UTC)", "Status", "By", "Evidence")]
        history += [
            [
                cell(_day(e["at"])[:-4]),
                cell(_label(e["status"]), color=tint.get(e["status"])),
                cell(e["by"]),
                cell(e["note"]),
            ]
            for e in f["history"]
        ]
        story += [
            p("Status history", label),
            grid(history, [28 * mm, 22 * mm, 40 * mm, width - 90 * mm]),
        ]
    if not findings:
        story.append(p("No findings are recorded."))

    # 5. Roadmap
    roadmap = [head("Fix within", "Severity", "Unresolved findings")]
    for s in SEVERITIES:
        refs = [f["ref"] for f in findings if f["severity"] == s and f["status"] in UNRESOLVED]
        roadmap.append(
            [
                cell(FIX_WINDOW[s]),
                cell(s.capitalize(), bold=True, color=shade[s]),
                cell(", ".join(refs) or "none"),
            ]
        )
    story += [
        KeepTogether(
            [
                p("5. Remediation roadmap and retest tracker", h2),
                grid(roadmap, [32 * mm, 26 * mm, width - 58 * mm]),
            ]
        ),
        Spacer(1, 4 * mm),
    ]
    if findings:
        tracker = [head("Ref", "Status", "Retest outcome", "Next step")]
        tracker += [
            [
                cell(f["ref"], bold=True),
                cell(_label(f["status"]), bold=True, color=tint.get(f["status"])),
                cell(f["retest_outcome"]),
                cell(f["next_step"]),
            ]
            for f in findings
        ]
        story.append(grid(tracker, [14 * mm, 24 * mm, 36 * mm, width - 74 * mm]))

    # 6 and 7
    story.append(p("6. Tested and not vulnerable", h2))
    if report["dead_ends"]:
        rows = [head("Area", "Attempted", "Why it failed", "Retry when", "Recorded")]
        rows += [
            [
                cell(d["area"]),
                cell(d["attempted"]),
                cell(d["reason"]),
                cell(d["retry_when"]),
                cell(d["at"][:10]),
            ]
            for d in report["dead_ends"]
        ]
        story.append(grid(rows, [28 * mm, 38 * mm, 50 * mm, width - 136 * mm, 20 * mm]))
    else:
        story.append(p("No dead ends are recorded."))
    story.append(p("7. Assessment history", h2))
    story.append(
        grid(
            [head("Day", "By", "What happened")]
            + [[cell(h["day"]), cell(h["by"]), cell(h["what"])] for h in report["history"]],
            [24 * mm, 52 * mm, width - 76 * mm],
        )
    )

    # Appendices
    story += [
        p("Appendix A. Definitions", h2),
        KeepTogether(
            grid(
                [head("Severity", "Meaning", "CVSS v3.1 range", "Fix within")]
                + [
                    [
                        cell(s.capitalize(), bold=True, color=shade[s]),
                        cell(SEVERITY_MEANING[s]),
                        cell(cvss.RANGES[s]),
                        cell(FIX_WINDOW[s]),
                    ]
                    for s in SEVERITIES
                ],
                [22 * mm, width - 82 * mm, 30 * mm, 30 * mm],
            )
        ),
        Spacer(1, 3 * mm),
        KeepTogether(
            grid(
                [head("Status", "Meaning")]
                + [
                    [cell(_label(s), bold=True, color=tint[s]), cell(STATUS_MEANING[s])]
                    for s in STATUSES
                ],
                [32 * mm, width - 32 * mm],
            )
        ),
        p("Appendix B. Tools and sources", h2),
        p(f"• {_tool(report)} (report format {report['schema']})"),
    ]
    story += [
        p(f"• {by}: {_plural(n, 'recorded event')}") for by, n in report["scope"]["sources"].items()
    ]
    story += [p("Appendix C. Limits", h2)]
    story += [p(f"• {item.replace('`', '')}", small) for item in LIMITS]

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 7)
        canvas.setFillColor(accent)
        canvas.drawString(18 * mm, A4[1] - 10 * mm, "CONFIDENTIAL")
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(muted)
        canvas.drawRightString(
            A4[0] - 18 * mm, A4[1] - 10 * mm, f"{report['document_id']} · {asset['identity'][:60]}"
        )
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(18 * mm, 10 * mm, f"Security Valley · report {report['report_id']}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"Security assessment report: {asset['identity'][:80]}",
        author="Security Valley",
        subject=f"Report {report['report_id']}",
    )
    document.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()
