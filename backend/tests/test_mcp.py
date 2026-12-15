"""The MCP server: sign-in, the tools, and what the website shows afterwards."""

import json
from typing import Any

import pytest
from conftest import PUBLIC_URL, Signer
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import mcp_server
from securityvalley.memory import AssetMemory, Finding, report
from securityvalley.memory.account import workspace_for
from securityvalley.memory.assets import asset_from_target
from securityvalley.memory.remote import RemoteGeniffy
from securityvalley.memory.store import MemoryUnavailableError


SHOP = "https://shop.example"
ACCEPT = "application/json, text/event-stream"


def call(client: TestClient, headers: dict[str, str], tool: str, **arguments: Any) -> Any:
    response = client.post(
        "/mcp",
        headers={**headers, "Accept": ACCEPT},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    text = result["content"][0]["text"] if result["content"] else ""
    if result.get("isError"):
        raise AssertionError(text)
    if "structuredContent" in result:
        content = result["structuredContent"]
        return content.get("result", content)
    return text


def test_without_a_token_the_client_is_sent_to_sign_in(client: TestClient) -> None:
    response = client.post("/mcp", json={}, headers={"Accept": ACCEPT})
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert f'resource_metadata="{PUBLIC_URL}/.well-known/oauth-protected-resource/mcp"' in challenge

    metadata = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert metadata["resource"] == f"{PUBLIC_URL}/mcp"
    assert metadata["authorization_servers"] == ["https://clerk.test"]


def test_only_access_tokens_for_this_server_are_accepted(
    client: TestClient, signer: Signer
) -> None:
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    refused = [
        signer.website(),  # a website session cannot call tools
        signer.agent(aud="https://other.test/mcp"),
        signer.agent(iss="https://evil.test"),
        signer.agent(exp=0),
        {"Authorization": f"Bearer {signer.token('at+jwt', private=stranger, sub='u')}"},
    ]
    for headers in refused:
        response = client.post("/mcp", json={}, headers={**headers, "Accept": ACCEPT})
        assert response.status_code == 401, headers


def test_tools_are_listed_for_a_signed_in_agent(client: TestClient, signer: Signer) -> None:
    response = client.post(
        "/mcp",
        headers={**signer.agent(), "Accept": ACCEPT},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert {"scan", "retest", "record_finding", "record_retest", "recall", "forget"} <= names


def test_a_regression_is_remembered_across_scans(client: TestClient, signer: Signer) -> None:
    agent = signer.agent()
    task = call(client, agent, "scan", target=SHOP)
    assert "first assessment" in task

    check = {"path": "/search?q='", "expect_status": 500, "expect_contains": "syntax"}
    saved = call(
        client,
        agent,
        "record_finding",
        target=SHOP,
        title="SQL injection in search",
        severity="high",
        category="sql-injection",
        endpoint="GET /search",
        check=check,
    )
    finding_id = saved["id"]
    call(
        client,
        agent,
        "record_dead_end",
        target=SHOP,
        area="GET /product",
        attempted="IDOR on id",
        reason="ids are checked against the session",
    )

    handed_out = call(client, agent, "retest", target=SHOP)
    assert handed_out["base_url"] == SHOP
    assert handed_out["checks"][0]["check"]["path"] == "/search?q='"

    fixed = call(
        client,
        agent,
        "record_retest",
        target=SHOP,
        finding_id=finding_id,
        still_vulnerable=False,
        evidence="now answers 200",
    )
    back = call(
        client,
        agent,
        "record_retest",
        target=SHOP,
        finding_id=finding_id,
        still_vulnerable=True,
        evidence="500 with a syntax error again",
    )
    assert (fixed["after"], back["after"]) == ("fixed", "regressed")

    recalled = call(client, agent, "recall", target=SHOP)
    assert "[regressed]" in recalled
    assert "IDOR on id" in recalled


def test_people_never_see_each_others_assets(client: TestClient, signer: Signer) -> None:
    call(client, signer.agent("user_a"), "decide", target=SHOP, text="Staging only.")
    assert call(client, signer.agent("user_a"), "list_assets")
    assert call(client, signer.agent("user_b"), "list_assets") == []
    assert "Staging only." not in call(client, signer.agent("user_b"), "recall", target=SHOP)


def test_forget_needs_confirmation(client: TestClient, signer: Signer) -> None:
    agent = signer.agent()
    call(client, agent, "decide", target=SHOP, text="Keep this.")
    response = client.post(
        "/mcp",
        headers={**agent, "Accept": ACCEPT},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "forget", "arguments": {"target": SHOP}},
        },
    )
    assert response.json()["result"]["isError"]
    call(client, agent, "forget", target=SHOP, confirm=True)
    assert call(client, agent, "list_assets") == []


def test_only_web_addresses_are_assets(client: TestClient, signer: Signer) -> None:
    response = client.post(
        "/mcp",
        headers={**signer.agent(), "Accept": ACCEPT},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "recall", "arguments": {"target": "file:///etc/passwd"}},
        },
    )
    assert response.json()["result"]["isError"]


def test_website_shows_history_and_assets(client: TestClient, signer: Signer) -> None:
    agent, site = signer.agent(), signer.website()
    call(client, agent, "scan", target=SHOP)
    call(
        client,
        agent,
        "record_finding",
        target=SHOP,
        title="Reflected XSS",
        severity="medium",
        details="token=abc123secretvalue in the page",
    )

    account = client.get("/api/account", headers=site).json()
    assert account["mcp_url"] == f"{PUBLIC_URL}/mcp"
    assert [a["identity"] for a in account["assets"]] == ["shop.example"]
    assert [e["action"] for e in account["activity"]] == ["finding", "scan"]

    space = account["assets"][0]["space"]
    detail = client.get(f"/api/assets/{space}", headers=site).json()
    assert detail["findings"][0]["title"] == "Reflected XSS"
    assert "abc123secretvalue" not in json.dumps(detail)

    other = signer.website("user_b")
    assert client.get(f"/api/assets/{space}", headers=other).status_code == 404
    assert client.post(f"/api/assets/{space}/forget", headers=other).status_code == 404
    assert client.post(f"/api/assets/{space}/forget", headers=site).json() == {"forgotten": True}
    assert client.get("/api/account", headers=site).json()["assets"] == []


def test_daily_call_limit(client: TestClient, signer: Signer, monkeypatch: Any) -> None:
    monkeypatch.setattr(mcp_server, "calls_today", mcp_server.DailyCalls(1))
    call(client, signer.agent(), "list_assets")
    response = client.post(
        "/mcp",
        headers={**signer.agent(), "Accept": ACCEPT},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "list_assets", "arguments": {}},
        },
    )
    assert response.json()["result"]["isError"]


def test_signed_in_cli_reaches_only_its_own_memory(client: TestClient, signer: Signer) -> None:
    def cli(user: str) -> RemoteGeniffy:
        token = signer.agent(user)["Authorization"].removeprefix("Bearer ")
        remote = RemoteGeniffy("http://testserver", lambda: token)
        remote._http = client
        return remote

    alice = cli("user_a")
    assert alice.request("whoami", {})["workspace"] == workspace_for("user_a")
    asset = asset_from_target("web_application", {"target_url": SHOP}, workspace_for("user_a"))
    memory = AssetMemory(asset, client=alice, run="scan-1")
    memory.save_finding(Finding(title="Open redirect", severity="low", endpoint="GET /go"))
    memory.decide("Staging only.")
    assert [f.title for f in memory.findings()] == ["Open redirect"]
    assert [d.text for d in memory.decisions()] == ["Staging only."]

    # The website sees what the CLI did
    account = client.get("/api/account", headers=signer.website("user_a")).json()
    assert [a["identity"] for a in account["assets"]] == ["shop.example"]

    # Someone else's CLI cannot read or erase it, even knowing the space's name
    bob = AssetMemory.__new__(AssetMemory)
    bob.asset, bob.run, bob._client = asset, "", cli("user_b")
    bob._mem = bob._client.space(asset.space)
    with pytest.raises(MemoryUnavailableError, match="403"):
        bob.findings()
    assert (
        client.post(
            "/api/cli/forget", json={"space": asset.space}, headers=signer.agent("user_b")
        ).status_code
        == 403
    )
    # nor the account space that holds the activity log
    account_space = f"sv_{workspace_for('user_a')}_account"
    response = client.post(
        "/api/cli/memory",
        json={
            "space": account_space,
            "operation": "files.get",
            "args": {"path": "/activity/log.json"},
        },
        headers=signer.agent("user_a"),
    )
    assert response.status_code == 403

    memory.forget()
    assert client.get("/api/account", headers=signer.website("user_a")).json()["assets"] == []


def test_cli_calls_need_an_access_token(client: TestClient, signer: Signer) -> None:
    for headers in ({}, signer.website()):
        assert client.post("/api/cli/whoami", json={}, headers=headers).status_code == 401


def test_reports_download_only_for_their_owner(client: TestClient, signer: Signer) -> None:
    agent, site = signer.agent(), signer.website()
    call(
        client,
        agent,
        "record_finding",
        target=SHOP,
        title="SQL injection in search",
        severity="high",
        category="sql-injection",
        details="cookie session=abc123secretvalue was needed",
        check={"path": "/search?q='", "expect_status": 500},
    )
    written = call(client, agent, "report_findings", target=SHOP)
    assert written["filename"].endswith(".md")
    assert "SQL injection in search" in written["markdown"]
    assert "CWE-89" in written["markdown"]
    assert written["pdf"] == "https://site.test/dashboard"

    space = client.get("/api/account", headers=site).json()["assets"][0]["space"]
    url = f"/api/assets/{space}/report"
    pdf = client.get(url, headers=site)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert 'filename="security-valley-shop-example-' in pdf.headers["content-disposition"]

    markdown = client.get(url, params={"format": "markdown"}, headers=site)
    assert markdown.text.startswith("# Security assessment report")
    data = client.get(url, params={"format": "json"}, headers=site).json()
    assert data["summary"]["totals"]["open"] == 1
    assert "abc123secretvalue" not in markdown.text + json.dumps(data)

    assert client.get(url, headers=signer.website("user_b")).status_code == 404
    assert client.get(url).status_code == 401
    assert client.get(url, params={"format": "html"}, headers=site).status_code == 422

    signed = client.get(
        url, params={"format": "json", "client": "Para Shop", "prepared_by": "Asha"}, headers=site
    ).json()
    assert signed["engagement"] == {"client": "Para Shop", "prepared_by": "Asha", "reviewed_by": ""}
    too_long = {"format": "json", "client": "x" * 121}
    assert client.get(url, params=too_long, headers=site).status_code == 422

    # The dashboard reads the same data without a download being logged.
    before = len(client.get("/api/account", headers=site).json()["activity"])
    shown = client.get(f"/api/assets/{space}/assessment", headers=site)
    assert shown.json()["findings"][0]["cwe"] == "CWE-89"
    assert len(client.get("/api/account", headers=site).json()["activity"]) == before
    assert (
        client.get(f"/api/assets/{space}/assessment", headers=signer.website("user_b")).status_code
        == 404
    )


def test_sample_assessment_is_a_current_report(client: TestClient, signer: Signer) -> None:
    site = signer.website()
    sample = client.get("/api/sample/assessment", headers=site).json()
    assert sample["schema"] == report.SCHEMA
    body = {k: v for k, v in sample.items() if k not in report._SEAL}
    assert (
        report._seal(body, sample["generated_at"], "")["content_sha256"] == sample["content_sha256"]
    )
    assert {f["status"] for f in sample["findings"]} == {"open", "regressed", "accepted_risk"}

    pdf = client.get("/api/sample/report", params={"client": "Para Shop"}, headers=site)
    assert pdf.content.startswith(b"%PDF")
    md = client.get("/api/sample/report", params={"format": "markdown"}, headers=site).text
    assert "## 4. Detailed findings" in md
    assert client.get("/api/sample/assessment").status_code == 401


def test_downloaded_reports_are_kept_as_they_were(
    client: TestClient, signer: Signer, geniffy: Any
) -> None:
    agent, site = signer.agent(), signer.website()
    finding = {"target": SHOP, "title": "SQL injection in search", "severity": "high"}
    call(client, agent, "record_finding", category="sql-injection", **finding)
    space = client.get("/api/account", headers=site).json()["assets"][0]["space"]
    history = f"/api/assets/{space}/reports"
    assert client.get(history, headers=site).json() == {"reports": []}

    first = client.get(
        f"/api/assets/{space}/report", params={"format": "json"}, headers=site
    ).json()
    client.get(f"/api/assets/{space}/report", headers=site)  # the same records: the same version
    call(client, agent, "record_finding", category="xss", **{**finding, "title": "Stored XSS"})
    client.get(f"/api/assets/{space}/report", params={"client": "Para Shop"}, headers=site)

    kept = client.get(history, headers=site).json()["reports"]
    assert len(kept) == 2
    old = next(entry for entry in kept if entry["report_id"] == first["report_id"])
    assert old["downloads"] == 2
    assert old["formats"] == ["json", "pdf"]
    assert old["findings"] == 1
    assert next(entry for entry in kept if entry is not old)["client"] == "Para Shop"

    again = client.get(f"{history}/{first['report_id']}", params={"format": "json"}, headers=site)
    assert again.json() == first  # one finding, though memory now holds two
    assert client.get(f"{history}/{first['report_id']}", headers=site).content.startswith(b"%PDF")

    other = signer.website("user_b")
    assert client.get(history, headers=other).status_code == 404
    assert client.get(f"{history}/{first['report_id']}", headers=other).status_code == 404
    assert client.get(f"{history}/../../assets", headers=site).status_code == 404
    assert client.get(f"{history}/{'0' * 16}", headers=site).status_code == 404

    # Erasing the asset takes its kept reports with it.
    files = geniffy._spaces[f"sv_{workspace_for('user_1')}_account"]["files"]
    assert any(path.startswith(f"/reports/{space}/") for path in files)
    client.post(f"/api/assets/{space}/forget", headers=site)
    assert not any(path.startswith(f"/reports/{space}/") for path in files)


def test_a_kept_report_that_was_changed_is_refused(
    client: TestClient, signer: Signer, geniffy: Any
) -> None:
    site = signer.website()
    client.get("/api/sample/report", params={"client": "Para Shop"}, headers=site)
    (kept,) = client.get("/api/sample/reports", headers=site).json()["reports"]
    assert kept["document_id"].startswith("SV-2026-")
    assert kept["unresolved"] == 3

    account = f"sv_{workspace_for('user_1')}_account"
    path = f"/reports/sample/{kept['report_id']}.json"
    copy = json.loads(geniffy._spaces[account]["files"][path])
    copy["findings"] = copy["findings"][:1]
    geniffy._spaces[account]["files"][path] = json.dumps(copy)
    assert client.get(f"/api/sample/reports/{kept['report_id']}", headers=site).status_code == 404
