"""The playbook library: fixed in the repository, and safe to hand to an agent."""

import pytest

from securityvalley.memory import playbooks
from securityvalley.memory.replay import SAFE_METHODS
from securityvalley.memory.report import _CWE, _OWASP, _slug


def test_every_playbook_is_named_once_and_can_be_fetched() -> None:
    assert len(playbooks.names()) == len(set(playbooks.names()))
    for name in playbooks.names():
        assert playbooks.get(name).name == name


def test_an_unknown_name_is_refused_rather_than_guessed() -> None:
    with pytest.raises(ValueError, match="No playbook named"):
        playbooks.get("sql_injection")  # the real one uses a dash


def test_every_oracle_would_still_match_after_redaction() -> None:
    """redact() rewrites anything that looks like a secret, and a rewritten oracle is dead."""
    for book in playbooks.PLAYBOOKS:
        for step in book.steps:
            assert playbooks.oracle_survives_redaction(step), f"{book.name}: {step.proof}"


def test_every_category_is_one_the_report_can_map() -> None:
    for book in playbooks.PLAYBOOKS:
        slug = _slug(book.category)
        assert slug in _CWE, f"{book.name} has no CWE"
        assert slug in _OWASP, f"{book.name} has no OWASP class"


def test_the_steps_are_aimed_at_the_endpoint_the_agent_chose() -> None:
    steps = playbooks.as_steps(playbooks.get("path-traversal"), "/files?name=")
    assert [step["step"] for step in steps] == [1, 2, 3]
    for step in steps:
        assert step["request"]["path"].startswith("/files?name=")
        assert step["purpose"]
        assert step["confirms"]


def test_an_endpoint_off_the_asset_is_refused() -> None:
    for endpoint in ("https://evil.example/", "//evil.example", "files", ""):
        with pytest.raises(ValueError, match="must be a path"):
            playbooks.as_steps(playbooks.get("idor"), endpoint)


def test_only_requests_that_may_change_data_carry_a_warning() -> None:
    for book in playbooks.PLAYBOOKS:
        for step in playbooks.as_steps(book, "/a"):
            unsafe = step["request"]["method"] not in SAFE_METHODS
            assert ("warning" in step) is unsafe


def test_the_library_cannot_be_added_to_at_runtime() -> None:
    """A target's answer must never be able to grow the library or edit a step."""
    assert isinstance(playbooks.PLAYBOOKS, tuple)
    with pytest.raises(AttributeError):
        playbooks.PLAYBOOKS[0].name = "changed"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        playbooks.PLAYBOOKS[0].steps[0].proof = "changed"  # type: ignore[misc]


def test_every_playbook_says_when_to_stop() -> None:
    for book in playbooks.PLAYBOOKS:
        assert book.stop_rules, f"{book.name} has no stop rules"
        assert book.applies_to
        assert book.severity


def test_the_demo_shop_playbooks_match_the_routes_the_shop_serves() -> None:
    """The three release 6 routes are what the showcase demonstrates."""
    for name, endpoint, proof in (
        ("template-injection", "/card?msg=", "1338337"),
        ("path-traversal", "/files?name=", "internal config"),
        ("open-redirect", "/go?next=", "example.invalid"),
    ):
        steps = playbooks.as_steps(playbooks.get(name), endpoint)
        assert any(proof in str(step["request"]["expect_contains"]) for step in steps)
