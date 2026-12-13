"""An assessment report for one asset, built from what its memory holds.

The report states only what was recorded: each finding with its proof, how and when it was
last checked, and its full status history. It never adds a judgement the memory does not
support. Every text in it may have come from a hostile target, so each format escapes it.

Formats: `build()` gives a dict (the JSON report), `to_markdown()` and `to_pdf()` render it.
"""

import hashlib
import json
import re
import shlex
from datetime import UTC, datetime
from typing import Any
from xml.sax.saxutils import escape

from .models import DeadEnd, Decision, Finding, _redact_all
from .store import AssetMemory


SCHEMA = "securityvalley.report/1"
SEVERITIES = ("critical", "high", "medium", "low", "info")
# Worst first: what an analyst has to act on comes before what is settled.
STATUSES = ("regressed", "open", "accepted_risk", "false_positive", "fixed")
UNRESOLVED = ("regressed", "open")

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
    "rce": 94,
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
    "business-logic": 840,
    "information-disclosure": 200,
    "info-leak": 200,
    "sensitive-data-exposure": 200,
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _cwe(category: str) -> str:
    number = _CWE.get(_slug(category))
    return f"CWE-{number}" if number else ""


def _rank(value: str, order: tuple[str, ...]) -> int:
    return order.index(value) if value in order else len(order)


def _source(run: str) -> str:
    """Who recorded an event, from the run name the memory kept."""
    if run.startswith("agent-"):
        return "coding agent over MCP"
    if run == "retest":
        return "securityvalley retest (replayed, no LLM)"
    if run == "console":
        return "a person, from the CLI"
    return f"assessment run {run}" if run else "not recorded"


def _curl(finding: Finding, base_url: str | None) -> str:
    check = finding.check
    if check is None or not base_url:
        return ""
    parts = ["curl", "-i", "-X", check.method, base_url.rstrip("/") + check.path]
    for name, value in check.headers.items():
        parts += ["-H", f"{name}: {value}"]
    if check.needs_auth:
        parts += ["-H", "Cookie: <your session>"]
    if check.body is not None:
        parts += ["--data-raw", check.body]
    return " ".join(shlex.quote(part) for part in parts)


def _finding(finding: Finding, base_url: str | None) -> dict[str, Any]:
    first, last = finding.history[0], finding.history[-1]
    proof = None
    if finding.check is not None:
        proof = {
            **finding.check.model_dump(),
            "url": (base_url.rstrip("/") + finding.check.path) if base_url else None,
            "curl": _curl(finding, base_url),
        }
    return {
        "id": finding.id,
        "title": finding.title,
        "severity": finding.severity.lower(),
        "status": finding.status,
        "category": finding.category,
        "cwe": _cwe(finding.category),
        "endpoint": finding.endpoint,
        "first_recorded": first.at,
        "last_changed": last.at,
        "last_checked_by": _source(last.run),
        "last_evidence": last.note,
        "replayable": proof is not None,
        "details": finding.details,
        "proof": proof,
        "history": [
            {"at": e.at, "status": e.status, "by": _source(e.run), "run": e.run, "note": e.note}
            for e in finding.history
        ],
    }


def _dead_end(dead_end: DeadEnd) -> dict[str, Any]:
    return dead_end.model_dump(include={"id", "area", "attempted", "reason", "retry_when", "at"})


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
            f"{len(unresolved)} unresolved finding{'s' if len(unresolved) != 1 else ''} "
            f"({totals['regressed']} regressed, {totals['open']} open). "
            f"Highest unresolved severity: {worst}."
        )
    else:
        posture = "No unresolved findings are recorded."
    return {"posture": posture, "matrix": matrix, "totals": totals}


def build(memory: AssetMemory, generated_at: str | None = None) -> dict[str, Any]:
    """The report as plain data. Its content hash covers everything but the hash and time."""
    asset = memory.asset
    findings = [_finding(f, asset.base_url) for f in memory.findings()]
    findings.sort(
        key=lambda f: (
            _rank(f["status"], STATUSES),
            _rank(f["severity"], SEVERITIES),
            f["first_recorded"],
        )
    )
    dead_ends = sorted((_dead_end(d) for d in memory.dead_ends()), key=lambda d: d["at"])
    decisions = sorted((_decision(d) for d in memory.decisions()), key=lambda d: d["at"])
    times = [e["at"] for f in findings for e in f["history"]]
    times += [d["at"] for d in dead_ends] + [d["at"] for d in decisions]
    # Records saved before a redaction rule existed are cleaned on the way out too.
    body: dict[str, Any] = _redact_all(
        {
            "schema": SCHEMA,
            "asset": {"identity": asset.identity, "kind": asset.kind, "base_url": asset.base_url},
            "period": {"first": min(times, default=None), "last": max(times, default=None)},
            "summary": _summary(findings),
            "findings": findings,
            "dead_ends": dead_ends,
            "decisions": decisions,
        }
    )
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    stamp = generated_at or datetime.now(UTC).isoformat(timespec="seconds")
    return {"report_id": digest[:16], "content_sha256": digest, "generated_at": stamp, **body}


def filename(report: dict[str, Any], extension: str) -> str:
    name = _slug(report["asset"]["identity"])[:60] or "asset"
    return f"security-valley-{name}-{report['generated_at'][:10]}.{extension}"


# Markdown


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]<>()#+!|~])")


def _md(text: str) -> str:
    """Text from the target, shown as text: no links, images, HTML or tables of its own."""
    return _MD_SPECIAL.sub(r"\\\1", " ".join(str(text).split()))


def _fence(text: str, info: str = "") -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{info}\n{text}\n{fence}"


def _day(stamp: str | None) -> str:
    return stamp.replace("T", " ")[:16] + " UTC" if stamp else "none"


def _label(value: str) -> str:
    return value.replace("_", " ")


def to_markdown(report: dict[str, Any]) -> str:  # noqa: PLR0912
    asset, summary = report["asset"], report["summary"]
    out = [
        "# Security assessment report",
        "",
        f"**Asset:** {_md(asset['identity'])}  ",
        f"**Base URL:** {_md(asset['base_url'] or 'none')}  ",
        f"**Asset type:** {_label(asset['kind'])}  ",
        f"**Period covered:** {_day(report['period']['first'])} to "
        f"{_day(report['period']['last'])}  ",
        f"**Generated:** {_day(report['generated_at'])}  ",
        f"**Report ID:** `{report['report_id']}`  ",
        f"**Content SHA-256:** `{report['content_sha256']}`",
        "",
        "## 1. Summary",
        "",
        summary["posture"],
        "",
        "| Severity | " + " | ".join(_label(s).capitalize() for s in STATUSES) + " |",
        "| --- |" + " ---: |" * len(STATUSES),
    ]
    for severity, row in summary["matrix"].items():
        if severity == "other" and not any(row.values()):
            continue
        out.append(
            f"| {severity.capitalize()} | " + " | ".join(str(row[s]) for s in STATUSES) + " |"
        )
    out += [
        "",
        f"{len(report['findings'])} findings, {len(report['dead_ends'])} dead ends and "
        f"{len(report['decisions'])} team decisions are recorded.",
        "",
        "## 2. Findings",
        "",
    ]
    if not report["findings"]:
        out.append("No findings are recorded.")
    for n, f in enumerate(report["findings"], 1):
        out += [
            f"### 2.{n} {_md(f['title'])}",
            "",
            "| Field | Value |",
            "| --- | --- |",
            f"| ID | `{f['id']}` |",
            f"| Status | **{_label(f['status'])}** |",
            f"| Severity | {f['severity']} |",
            f"| Category | {_md(f['category'] or 'not recorded')} |",
            f"| CWE | {f['cwe'] or 'not mapped'} |",
            f"| Endpoint | {_md(f['endpoint'] or 'not recorded')} |",
            f"| First recorded | {_day(f['first_recorded'])} |",
            f"| Last status change | {_day(f['last_changed'])}, by {_md(f['last_checked_by'])} |",
            f"| Replayable proof | {'yes' if f['replayable'] else 'no'} |",
            "",
        ]
        if f["details"]:
            out += ["**Details as recorded**", "", _fence(f["details"], "text"), ""]
        if f["proof"]:
            p = f["proof"]
            expects = []
            if p["expect_status"] is not None:
                expects.append(f"status {p['expect_status']}")
            if p["expect_contains"]:
                expects.append(f"body contains {json.dumps(p['expect_contains'])}")
            out += [
                "**Proof of concept**",
                "",
                f"The finding is present when the response has {' and '.join(expects)}."
                + (" The request needs a signed-in session." if p["needs_auth"] else ""),
                "",
            ]
            if p["curl"]:
                out += [_fence(p["curl"], "bash"), ""]
            else:
                out += [_fence(f"{p['method']} {p['path']}\n\n{p['body'] or ''}".strip()), ""]
        out += ["**Status history**", "", "| When (UTC) | Status | By | Evidence |"]
        out.append("| --- | --- | --- | --- |")
        for e in f["history"]:
            out.append(
                f"| {_day(e['at'])[:-4]} | {_label(e['status'])} | {_md(e['by'])} | "
                f"{_md(e['note']) or ' '} |"
            )
        out.append("")
    out += ["## 3. Dead ends (tested, nothing found)", ""]
    if report["dead_ends"]:
        out += ["| Area | Attempted | Why it failed | Retry when | Recorded |"]
        out.append("| --- | --- | --- | --- | --- |")
        out += [
            f"| {_md(d['area'])} | {_md(d['attempted'])} | {_md(d['reason'])} | "
            f"{_md(d['retry_when']) or ' '} | {d['at'][:10]} |"
            for d in report["dead_ends"]
        ]
    else:
        out.append("No dead ends are recorded.")
    out += ["", "## 4. Team decisions", ""]
    if report["decisions"]:
        out += [f"- `{d['id']}` ({d['at'][:10]}): {_md(d['text'])}" for d in report["decisions"]]
    else:
        out.append("No team decisions are recorded.")
    out += ["", "## 5. Definitions and limits", "", "**Statuses**", ""]
    out += [f"- **{_label(s)}**: {STATUS_MEANING[s]}" for s in STATUSES]
    out += ["", "**Severities**", ""]
    out += [f"- **{s}**: {SEVERITY_MEANING[s]}" for s in SEVERITIES]
    out += ["", "**Limits**", ""]
    out += [f"- {line}" for line in LIMITS]
    out.append("")
    return "\n".join(out)


LIMITS = (
    "This report lists only what was recorded in Security Valley's memory for this asset. "
    "A missing finding is not evidence that a weakness is absent.",
    "Findings recorded by a coding agent are as reported by that agent. Security Valley "
    "re-checks a finding only when `securityvalley retest` replays its proof, shown as "
    "'replayed, no LLM'.",
    "Secrets such as tokens, cookies and passwords are removed before anything is stored. "
    "A proof that needed one says it needs a signed-in session.",
    "Text in this report can come from the tested system. It is reproduced as data.",
    "CWE numbers are given only for exact category names, never inferred from a title.",
    "Times are UTC. The content SHA-256 covers everything except the report ID, the "
    "hash itself and the generation time, so two reports with the same hash hold the "
    "same records.",
)


# PDF


def to_pdf(report: dict[str, Any]) -> bytes:  # noqa: PLR0915
    """The same content as the Markdown report, laid out for printing and sharing."""
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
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
    tint = {
        "regressed": colors.HexColor("#b42318"),
        "open": colors.HexColor("#d92d20"),
        "fixed": colors.HexColor("#067647"),
        "accepted_risk": colors.HexColor("#b54708"),
        "false_positive": colors.HexColor("#667085"),
    }
    base = ParagraphStyle(
        "base", fontName="Helvetica", fontSize=9, leading=12.5, textColor=ink, alignment=TA_LEFT
    )
    small = ParagraphStyle("small", parent=base, fontSize=8, leading=10.5, textColor=muted)
    h1 = ParagraphStyle(
        "h1", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=24, spaceAfter=2 * mm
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
        spaceBefore=4 * mm,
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

    def wrap(text: str, width: int = 105) -> str:
        lines = []
        for raw in str(text).splitlines() or [""]:
            rest = raw
            while len(rest) > width:
                lines.append(rest[:width])
                rest = "  " + rest[width:]
            lines.append(rest)
        return "\n".join(lines)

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
            style += [
                ("LINEBELOW", (0, 0), (-1, 0), 1, ink),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ]
        table.setStyle(TableStyle(style))
        return table

    def cell(text: str, bold: bool = False, color: Any = None) -> Paragraph:
        style = ParagraphStyle(
            "cell",
            parent=base,
            fontSize=8.3,
            leading=10.8,
            fontName="Helvetica-Bold" if bold else "Helvetica",
            textColor=color or ink,
        )
        return Paragraph(escape(str(text)), style)

    asset, summary = report["asset"], report["summary"]
    width = A4[0] - 36 * mm
    story: list[Any] = [
        p(
            "SECURITY VALLEY · ASSESSMENT REPORT",
            ParagraphStyle("k", parent=small, textColor=accent, fontName="Helvetica-Bold"),
        ),
        Spacer(1, 2 * mm),
        p(asset["identity"], h1),
        grid(
            [
                [cell("Base URL", bold=True), cell(asset["base_url"] or "none")],
                [cell("Asset type", bold=True), cell(_label(asset["kind"]))],
                [
                    cell("Period covered", bold=True),
                    cell(f"{_day(report['period']['first'])} to {_day(report['period']['last'])}"),
                ],
                [cell("Generated", bold=True), cell(_day(report["generated_at"]))],
                [cell("Report ID", bold=True), cell(report["report_id"])],
                [cell("Content SHA-256", bold=True), cell(report["content_sha256"])],
            ],
            [38 * mm, width - 38 * mm],
            header=False,
        ),
        p("1. Summary", h2),
        p(summary["posture"], ParagraphStyle("posture", parent=base, fontName="Helvetica-Bold")),
        Spacer(1, 2 * mm),
    ]
    matrix = [
        [cell("Severity", bold=True)] + [cell(_label(s).capitalize(), bold=True) for s in STATUSES]
    ]
    for severity, row in summary["matrix"].items():
        if severity == "other" and not any(row.values()):
            continue
        matrix.append(
            [cell(severity.capitalize())]
            + [
                cell(
                    str(row[s]),
                    bold=row[s] > 0 and s in UNRESOLVED,
                    color=tint[s] if row[s] and s in UNRESOLVED else None,
                )
                for s in STATUSES
            ]
        )
    story += [
        grid(matrix, [32 * mm] + [(width - 32 * mm) / len(STATUSES)] * len(STATUSES)),
        Spacer(1, 2 * mm),
        p(
            f"{len(report['findings'])} findings, {len(report['dead_ends'])} dead ends and "
            f"{len(report['decisions'])} team decisions are recorded.",
            small,
        ),
        p("2. Findings", h2),
    ]
    if not report["findings"]:
        story.append(p("No findings are recorded."))
    for n, f in enumerate(report["findings"], 1):
        facts = [
            ("ID", f["id"]),
            ("Status", _label(f["status"])),
            ("Severity", f["severity"]),
            ("Category", f["category"] or "not recorded"),
            ("CWE", f["cwe"] or "not mapped"),
            ("Endpoint", f["endpoint"] or "not recorded"),
            ("First recorded", _day(f["first_recorded"])),
            ("Last status change", f"{_day(f['last_changed'])}, by {f['last_checked_by']}"),
            ("Replayable proof", "yes" if f["replayable"] else "no"),
        ]
        rows = [
            [
                cell(k, bold=True),
                cell(v, bold=k == "Status", color=tint.get(f["status"]) if k == "Status" else None),
            ]
            for k, v in facts
        ]
        block: list[Any] = [
            p(f"2.{n}  {f['title']}", h3),
            grid(rows, [38 * mm, width - 38 * mm], header=False),
        ]
        story.append(KeepTogether(block))
        if f["details"]:
            story += [p("Details as recorded", label), Preformatted(wrap(f["details"]), code)]
        if f["proof"]:
            pr = f["proof"]
            expects = []
            if pr["expect_status"] is not None:
                expects.append(f"status {pr['expect_status']}")
            if pr["expect_contains"]:
                expects.append(f"body contains {json.dumps(pr['expect_contains'])}")
            story += [
                p("Proof of concept", label),
                p(
                    f"The finding is present when the response has {' and '.join(expects)}."
                    + (" The request needs a signed-in session." if pr["needs_auth"] else "")
                ),
                Preformatted(
                    wrap(pr["curl"] or f"{pr['method']} {pr['path']}\n{pr['body'] or ''}"), code
                ),
            ]
        history = [[cell(h, bold=True) for h in ("When (UTC)", "Status", "By", "Evidence")]]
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
    story.append(p("3. Dead ends (tested, nothing found)", h2))
    if report["dead_ends"]:
        rows = [
            [
                cell(h, bold=True)
                for h in ("Area", "Attempted", "Why it failed", "Retry when", "Recorded")
            ]
        ]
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
        story.append(grid(rows, [30 * mm, 38 * mm, 46 * mm, width - 136 * mm, 22 * mm]))
    else:
        story.append(p("No dead ends are recorded."))
    story.append(p("4. Team decisions", h2))
    if report["decisions"]:
        rows = [[cell(h, bold=True) for h in ("ID", "Date", "Decision")]]
        rows += [[cell(d["id"]), cell(d["at"][:10]), cell(d["text"])] for d in report["decisions"]]
        story.append(grid(rows, [26 * mm, 22 * mm, width - 48 * mm]))
    else:
        story.append(p("No team decisions are recorded."))
    story += [p("5. Definitions and limits", h2), p("Statuses", label)]
    story.append(
        grid(
            [[cell(_label(s), bold=True), cell(STATUS_MEANING[s])] for s in STATUSES],
            [32 * mm, width - 32 * mm],
            header=False,
        )
    )
    story.append(p("Severities", label))
    story.append(
        grid(
            [[cell(s, bold=True), cell(SEVERITY_MEANING[s])] for s in SEVERITIES],
            [32 * mm, width - 32 * mm],
            header=False,
        )
    )
    story.append(p("Limits", label))
    story += [p(f"• {item.replace('`', '')}", small) for item in LIMITS]

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(
            18 * mm,
            10 * mm,
            f"Security Valley · report {report['report_id']} · {asset['identity'][:70]}",
        )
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
