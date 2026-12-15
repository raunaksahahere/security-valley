"""The playbook tools: what an agent is handed, and what it is never handed."""

from typing import Any

from conftest import Signer
from fastapi.testclient import TestClient
from test_mcp import SHOP, call

from securityvalley.memory import playbooks


def test_the_library_is_listed_with_what_each_one_is_for(
    client: TestClient, signer: Signer
) -> None:
    listed = call(client, signer.agent(), "playbooks")
    assert [book["name"] for book in listed] == playbooks.names()
    assert all(book["use_it_when"] for book in listed)
    assert all(book["title"] for book in listed)
    sqli = next(book for book in listed if book["name"] == "sql-injection")
    assert [param["name"] for param in sqli["takes"]] == ["marker"]
    assert sqli["takes"][0]["pick_your_own"] is True


def test_a_playbook_comes_back_aimed_at_the_endpoint(client: TestClient, signer: Signer) -> None:
    handed = call(
        client,
        signer.agent(),
        "playbook",
        target=SHOP,
        name="template-injection",
        endpoint="/card?msg=",
    )
    assert handed["playbook"] == "template-injection"
    assert handed["category"] == "ssti"
    assert handed["base_url"] == SHOP
    paths = [step["request"]["path"] for step in handed["steps"]]
    assert all(path.startswith("/card?msg=") for path in paths)
    assert "1338337" in str(handed["steps"])
    assert handed["stop_rules"]


def test_an_unknown_playbook_is_refused_and_the_real_ones_are_named(
    client: TestClient, signer: Signer
) -> None:
    answer = call(client, signer.agent(), "playbook", target=SHOP, name="nope", endpoint="/a")
    assert "No playbook named" in answer["error"]
    assert "template-injection" in answer["error"]
    assert "steps" not in answer


def test_an_endpoint_that_is_not_a_path_on_the_asset_is_refused(
    client: TestClient, signer: Signer
) -> None:
    for endpoint in ("https://evil.example/", "evil.example", ""):
        answer = call(
            client, signer.agent(), "playbook", target=SHOP, name="idor", endpoint=endpoint
        )
        assert "must be a path" in answer["error"]


def test_a_request_that_may_change_data_is_handed_over_with_a_warning(
    client: TestClient, signer: Signer
) -> None:
    handed = call(
        client,
        signer.agent(),
        "playbook",
        target=SHOP,
        name="nosql-injection",
        endpoint="/api/login",
    )
    posts = [step for step in handed["steps"] if step["request"]["method"] == "POST"]
    assert posts
    assert all("warning" in step for step in posts)


def test_the_website_session_cannot_ask_for_a_playbook(client: TestClient, signer: Signer) -> None:
    response = client.post(
        "/mcp",
        headers={**signer.website(), "Accept": "application/json, text/event-stream"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "playbooks", "arguments": {}},
        },
    )
    assert response.status_code == 401


def test_asking_for_a_playbook_is_written_to_the_account_log(
    client: TestClient, signer: Signer
) -> None:
    agent = signer.agent()
    call(client, agent, "playbook", target=SHOP, name="idor", endpoint="/orders/")
    events: Any = call(client, agent, "history")
    assert any("playbook" in str(event) and "idor" in str(event) for event in events)


def test_the_agent_can_supply_the_assets_own_values(client: TestClient, signer: Signer) -> None:
    """A default oracle describes the demo shop, and would never match another asset."""
    handed = call(
        client,
        signer.agent(),
        "playbook",
        target=SHOP,
        name="sql-injection",
        endpoint="/search?q=",
        values={"marker": "zq7v"},
    )
    assert handed["used"] == {"marker": "zq7v"}
    assert "zq7v" in handed["steps"][0]["request"]["path"]
    attacks = [step for step in handed["steps"] if step["kind"] == "proof"]
    assert attacks
    # The proof is what the database writes, never the word we sent it.
    assert all(step["request"]["expect_contains"] != "zq7v" for step in attacks)


def test_a_parameter_the_playbook_does_not_take_is_refused(
    client: TestClient, signer: Signer
) -> None:
    answer = call(
        client,
        signer.agent(),
        "playbook",
        target=SHOP,
        name="idor",
        endpoint="/orders/",
        values={"marker": "x"},
    )
    assert "no parameter" in answer["error"]
    assert "steps" not in answer


def test_a_baseline_step_is_marked_so_it_is_never_recorded(
    client: TestClient, signer: Signer
) -> None:
    handed = call(client, signer.agent(), "playbook", target=SHOP, name="idor", endpoint="/orders/")
    assert handed["steps"][0]["kind"] == "baseline"
    assert [step["kind"] for step in handed["steps"][1:]] == ["proof"]
    assert "baseline" in handed["how"]


def test_an_endpoint_a_browser_would_send_to_another_host_is_refused(
    client: TestClient, signer: Signer
) -> None:
    for endpoint in ("/a\\evil.example", "/a#b", "/a b"):
        answer = call(
            client, signer.agent(), "playbook", target=SHOP, name="idor", endpoint=endpoint
        )
        assert "endpoint must" in answer["error"]


def test_asking_for_a_playbook_does_not_add_the_asset_to_the_list(
    client: TestClient, signer: Signer
) -> None:
    agent = signer.agent()
    other = "https://never-tested.example"
    call(client, agent, "playbook", target=other, name="idor", endpoint="/orders/")
    listed: Any = call(client, agent, "list_assets")
    assert "never-tested.example" not in str(listed)
