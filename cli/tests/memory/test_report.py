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


def test_vapt_sections_come_only_from_the_records(
    remember: Callable[..., AssetMemory],
) -> None:
    memory = _filled(remember)
    memory.run = "agent-2026-12-14"
    memory.save_finding(
        Finding(
            title="SQL injection in search",
            severity="high",
            category="sql-injection",
            endpoint="GET /search",
            impact="Reads the product table.",
            remediation='db.execute("... LIKE ?", (term,))',
            cvss="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
        )
    )
    data = report.build(
        memory,
        generated_at="2026-12-14T10:00:00+00:00",
        engagement={"client": "Para Shop", "prepared_by": "  Asha \n R ", "reviewed_by": ""},
    )

    assert data["schema"] == "securityvalley.report/2"
    assert data["document_id"].startswith("SV-2026-")
    assert data["engagement"] == {"client": "Para Shop", "prepared_by": "Asha R", "reviewed_by": ""}
    # Highest severity first, each with a stable reference.
    assert [(f["ref"], f["severity"]) for f in data["findings"]] == [
        ("SV-01", "critical"),
        ("SV-02", "high"),
        ("SV-03", "low"),
    ]
    critical, sqli, fixed = data["findings"]
    assert sqli["cvss"] == {
        "range": "7.0 to 8.9",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
        "score": 7.5,
        "rating": "high",
    }
    assert critical["cvss"]["score"] is None  # no vector, so no score: only the range
    assert critical["cvss"]["range"] == "9.0 to 10.0"
    assert sqli["owasp"] == "A03:2021 Injection"
    assert (sqli["impact"], sqli["fix_window"], fixed["fix_window"]) == (
        "Reads the product table.",
        "7 to 14 days",
        None,
    )
    assert sqli["proof"]["steps"][-1] == (
        'The finding is present when the response has status 500 and contains "syntax".'
    )
    assert critical["proof"]["steps"][0].startswith("Sign in to the application.")
    assert fixed["retest_outcome"] == f"Verified fixed on {fixed['last_changed'][:10]}"
    assert sqli["retest_outcome"] == "Not yet replayed"
    assert "with a session (--header)" in critical["next_step"]
    assert data["scope"]["endpoints"] == ["GET /product", "GET /search"]
    history = data["history"]
    assert any(h["by"] == "coding agent over MCP" and "still present" in h["what"] for h in history)
    assert any("1 fixed" in h["what"] for h in history)

    summary = report.executive(data)
    assert summary[0].endswith("Overall rating: critical risk.")
    assert summary[1].startswith("The most serious unresolved issue is SV-01, Debug page")

    text = report.to_markdown(data)
    for heading in (
        "## Document control",
        "## 1. Executive summary",
        "## 2. Scope, rules of engagement and method",
        "## 3. Risk rating and findings index",
        "## 4. Detailed findings",
        "## 5. Remediation roadmap and retest tracker",
        "## 6. Tested and not vulnerable",
        "## 7. Assessment history",
        "## Appendix A. Definitions",
    ):
        assert heading in text
    assert "| Prepared by | Asha R |" in text
    assert "| Reviewed by | Not stated |" in text
    assert "7.5 (high)" in text
    assert "1 team decisions" not in text
    assert report.to_pdf(data).startswith(b"%PDF")


def test_regression_is_called_out(remember: Callable[..., AssetMemory]) -> None:
    memory = remember(run="agent-2026-12-13")
    finding = memory.save_finding(Finding(title="SQLi", severity="high", category="sqli"))
    memory.run = "retest"
    memory.set_status(finding, "fixed", "no longer matches")
    memory.set_status(finding, "regressed", "matches again")

    data = report.build(memory)

    assert any("the fix was lost" in line for line in report.executive(data))
    assert data["findings"][0]["retest_outcome"].startswith("Still present on")


def test_engagement_changes_are_sealed_again(remember: Callable[..., AssetMemory]) -> None:
    data = report.build(_filled(remember), generated_at="2026-12-14T10:00:00+00:00")
    signed = report.with_engagement(data, {"client": "Para Shop"})

    assert signed["engagement"]["client"] == "Para Shop"
    assert signed["content_sha256"] != data["content_sha256"]
    assert report.with_engagement(signed, {}) == data


def test_weakness_tables_follow_the_cwe_and_owasp_lists():
    assert report._cwe("Password reset poisoning") == "CWE-640"
    assert report._cwe("prototype-pollution") == "CWE-1321"
    assert report._cwe("oauth-missing-state") == "CWE-352"
    # Broad or guessed entries stay unmapped: CWE-840 is a prohibited grouping, RCE is an impact.
    assert report._cwe("business-logic") == ""
    assert report._cwe("rce") == ""
    assert report._OWASP["cors"] == "A05:2021 Security Misconfiguration"
    assert report._OWASP["http-request-smuggling"].startswith("A04")
