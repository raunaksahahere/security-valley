import json
from collections.abc import Callable

from securityvalley.memory import report
from securityvalley.memory.models import DeadEnd, Finding, ReplayCheck
from securityvalley.memory.store import AssetMemory


def _filled(remember: Callable[..., AssetMemory]) -> AssetMemory:
    memory = remember(run="agent-2026-12-13")
    memory.save_finding(
        Finding(
            title="SQL injection in search",
            severity="high",
            category="sql-injection",
            endpoint="GET /search",
            details="`q` is pasted into the query. <script>alert(1)</script> | [x](http://evil)",
            check=ReplayCheck(path="/search?q='", expect_status=500, expect_contains="syntax"),
        )
    )
    fixed = memory.save_finding(
        Finding(title="Greeting reflects input", severity="low", category="made-up-class")
    )
    memory.run = "retest"
    memory.set_status(fixed, "fixed", "GET /hello no longer reflects the input")
    memory.save_finding(
        Finding(
            title="Debug page",
            severity="critical",
            check=ReplayCheck(path="/debug", expect_status=200, headers={"Cookie": "session=abc"}),
        )
    )
    memory.save_dead_end(
        DeadEnd(area="GET /product", attempted="IDOR on id", reason="ids are signed")
    )
    memory.decide("The greeting page is being removed.")
    return memory


def test_report_orders_and_states_only_what_is_recorded(
    remember: Callable[..., AssetMemory],
) -> None:
    data = report.build(_filled(remember), generated_at="2026-12-13T10:00:00+00:00")

    assert [f["title"] for f in data["findings"]] == [
        "Debug page",
        "SQL injection in search",
        "Greeting reflects input",
    ]
    critical, sqli, fixed = data["findings"]
    assert data["summary"]["posture"] == (
        "2 unresolved findings (0 regressed, 2 open). Highest unresolved severity: critical."
    )
    assert data["summary"]["matrix"]["high"]["open"] == 1
    assert sqli["cwe"] == "CWE-89"
    assert fixed["cwe"] == ""
    assert sqli["proof"]["curl"] == "curl -i -X GET 'http://shop.test/search?q='\"'\"''"
    assert critical["proof"]["needs_auth"]
    assert "session=abc" not in json.dumps(data)
    assert fixed["last_checked_by"] == "securityvalley retest (replayed, no LLM)"
    assert sqli["last_checked_by"] == "coding agent over MCP"
    assert len(data["dead_ends"]) == 1
    assert len(data["decisions"]) == 1

    again = report.build(_filled(remember), generated_at="2027-01-01T00:00:00+00:00")
    assert again["content_sha256"] != ""
    assert report.filename(data, "pdf") == "security-valley-shop-test-2026-12-13.pdf"


def test_markdown_shows_hostile_text_as_text(remember: Callable[..., AssetMemory]) -> None:
    text = report.to_markdown(report.build(_filled(remember)))

    assert "# Security assessment report" in text
    assert "<script>" not in text.split("```text")[0]
    assert "````text\n`q` is pasted" not in text  # the fence only grows when needed
    assert "```text\n`q` is pasted into the query." in text
    assert "\\[x\\]\\(http://evil\\)" not in text  # details stay inside the fence, verbatim
    assert "| open | coding agent over MCP |" in text or "| **open** |" in text


def test_pdf_is_a_pdf(remember: Callable[..., AssetMemory]) -> None:
    pdf = report.to_pdf(report.build(_filled(remember)))

    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000


def test_empty_memory_still_reports(remember: Callable[..., AssetMemory]) -> None:
    data = report.build(remember())

    assert data["summary"]["posture"] == "No unresolved findings are recorded."
    assert "No findings are recorded." in report.to_markdown(data)
    assert report.to_pdf(data).startswith(b"%PDF")
