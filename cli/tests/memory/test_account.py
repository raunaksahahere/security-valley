from securityvalley.memory import account as account_module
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
