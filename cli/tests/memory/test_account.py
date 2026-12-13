from securityvalley.memory import account as account_module
from securityvalley.memory import report
from securityvalley.memory.account import Account, workspace_for

from .conftest import FakeGeniffy


def test_assets_are_kept_per_person(geniffy: FakeGeniffy) -> None:
    alice, bob = Account("user_a", client=geniffy), Account("user_b", client=geniffy)
    memory = alice.asset("https://shop.example:8443/login")
    memory.decide("Staging only.")

    assert memory.asset.space.startswith(f"sv_{workspace_for('user_a')}_")
    assert [entry.identity for entry in alice.assets()] == ["shop.example:8443"]
    assert bob.assets() == []
    assert alice.owned(memory.asset.space) is not None
    assert bob.owned(memory.asset.space) is None
    assert alice.owned("sv_local_shop_abc") is None
    assert alice.owned("../" + memory.asset.space) is None


def test_drop_erases_the_asset_and_its_index(geniffy: FakeGeniffy) -> None:
    alice = Account("user_a", client=geniffy)
    space = alice.asset("https://shop.example").asset.space
    alice.owned(space).decide("Keep it.")  # type: ignore[union-attr]

    Account("user_b", client=geniffy).drop(space)
    assert space in geniffy._spaces

    alice.drop(space)
    assert space not in geniffy._spaces
    assert alice.assets() == []


def test_activity_is_newest_first_capped_and_redacted(
    geniffy: FakeGeniffy, monkeypatch: object
) -> None:
    monkeypatch.setattr(account_module, "KEEP_EVENTS", 3)  # type: ignore[attr-defined]
    alice = Account("user_a", client=geniffy)
    for number in range(5):
        alice.log("scan", "shop.example", f"run {number}")
    alice.log("finding", "shop.example", "password=hunter2hunter2 in the page")

    events = alice.activity()
    assert [e.action for e in events] == ["finding", "scan", "scan"]
    assert "hunter2hunter2" not in events[0].summary
    assert Account("user_b", client=geniffy).activity() == []


def test_kept_reports_are_capped_and_only_for_their_owner(
    geniffy: FakeGeniffy, monkeypatch: object
) -> None:
    monkeypatch.setattr(account_module, "KEEP_REPORTS", 2)  # type: ignore[attr-defined]
    alice, bob = Account("user_a", client=geniffy), Account("user_b", client=geniffy)
    memory = alice.asset("https://shop.example")
    space = memory.asset.space
    made = []
    for number in range(3):
        memory.decide(f"Rule {number}.")
        made.append(report.build(memory, generated_at=f"2026-12-1{number}T10:00:00+00:00"))
        assert alice.keep_report(space, made[-1], "pdf") is not None

    kept = alice.reports(space)
    assert [entry.report_id for entry in kept] == [made[2]["report_id"], made[1]["report_id"]]
    assert alice.issued_report(space, made[0]["report_id"]) is None
    assert alice.issued_report(space, made[1]["report_id"]) == made[1]

    assert bob.keep_report(space, made[2], "pdf") is None
    assert bob.reports(space) == []
    assert bob.issued_report(space, made[2]["report_id"]) is None
    assert alice.issued_report(space, "../assets/x") is None

    unsealed = {**made[2], "findings": [{"title": "made up"}]}
    assert alice.keep_report(space, unsealed, "pdf") is None
