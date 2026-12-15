"""The playbook library: fixed in the repository, and safe to hand to an agent."""

import re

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
        values = playbooks.settings(book)
        for step in book.steps:
            assert playbooks.oracle_survives_redaction(step, values), f"{book.name}: {step.proof}"


def test_every_category_is_one_the_report_can_map() -> None:
    for book in playbooks.PLAYBOOKS:
        slug = _slug(book.category)
        assert slug in _CWE, f"{book.name} has no CWE"
        assert slug in _OWASP, f"{book.name} has no OWASP class"


def test_each_playbook_opens_with_exactly_one_baseline_step() -> None:
    """Without a baseline, 'nothing matched' cannot be told from 'the route was not there'."""
    for book in playbooks.PLAYBOOKS:
        steps = playbooks.as_steps(book, "/x")
        baselines = [step["step"] for step in steps if step["kind"] == "baseline"]
        assert baselines == [1], f"{book.name} baselines: {baselines}"
        assert len(steps) > 1, f"{book.name} has only a baseline"
        assert all(step["kind"] in ("baseline", "proof") for step in steps)


def test_a_baseline_oracle_is_never_reused_by_a_proof_step() -> None:
    """A baseline matches a sound asset, so a proof sharing its oracle would be a false alarm."""
    for book in playbooks.PLAYBOOKS:
        steps = playbooks.as_steps(book, "/x")
        baseline = steps[0]["request"].get("expect_contains")
        proofs = [step["request"].get("expect_contains") for step in steps[1:]]
        assert baseline not in proofs, f"{book.name} proves nothing new"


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


def test_a_parameter_the_agent_chose_reaches_the_payload_and_the_oracle() -> None:
    steps = playbooks.as_steps(playbooks.get("sql-injection"), "/search?q=", {"marker": "zq7v"})
    union = [step for step in steps if step["kind"] == "proof"]
    assert union
    for step in union:
        assert "zq7v" in step["request"]["path"]
        assert step["request"]["expect_contains"] == "zq7v"


def test_a_parameter_that_was_left_out_falls_back_to_its_default() -> None:
    book = playbooks.get("idor")
    assert playbooks.settings(book)["id_mine"] == "1"
    assert playbooks.settings(book, {"id_mine": "77"})["id_mine"] == "77"


def test_a_parameter_the_playbook_does_not_take_is_refused() -> None:
    with pytest.raises(ValueError, match="no parameter"):
        playbooks.as_steps(playbooks.get("idor"), "/orders/", {"marker": "x"})


def test_no_placeholder_is_left_unfilled_anywhere() -> None:
    """A stray {name} would be sent to the asset as text and match nothing.

    A JSON body has braces of its own, so this looks for a placeholder's shape only.
    """
    placeholder = re.compile(r"\{[a-z_]+\}")
    for book in playbooks.PLAYBOOKS:
        for step in playbooks.as_steps(book, "/x"):
            request = step["request"]
            for part in (request["path"], request.get("body"), request.get("expect_contains")):
                assert not placeholder.search(str(part or "")), f"{book.name}: {part}"


def test_only_requests_that_may_change_data_carry_a_warning() -> None:
    for book in playbooks.PLAYBOOKS:
        for step in playbooks.as_steps(book, "/a"):
            unsafe = step["request"]["method"] not in SAFE_METHODS
            assert ("warning" in step) is unsafe


def test_no_step_relies_on_an_answer_that_proves_nothing() -> None:
    """run_check calls 404, 429 and 5xx inconclusive, so a step expecting one can never pass."""
    for book in playbooks.PLAYBOOKS:
        for step in book.steps:
            if step.status is not None:
                assert step.status not in (404, 429), f"{book.name}: {step.status}"
                assert step.status < 500, f"{book.name}: {step.status}"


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


def test_the_demo_shop_defaults_describe_the_demo_shop() -> None:
    """The showcase runs with no parameters, so the defaults have to be the shop's."""
    for name, endpoint, proof in (
        ("template-injection", "/card?msg=", "1338337"),
        ("path-traversal", "/files?name=", "internal config"),
        ("open-redirect", "/go?next=", "example.invalid"),
        ("idor", "/orders/", "ravi@shop.test"),
    ):
        steps = playbooks.as_steps(playbooks.get(name), endpoint)
        assert any(proof in str(step["request"].get("expect_contains")) for step in steps)


def test_an_endpoint_a_url_parser_would_read_as_another_host_is_refused() -> None:
    """A browser turns a backslash into a slash and strips tabs, so /\\evil becomes //evil."""
    for endpoint in ("/a\\evil.example", "/\t/evil.example", "/a\n/b", "/a b", "/a#b"):
        with pytest.raises(ValueError, match="endpoint must"):
            playbooks.as_steps(playbooks.get("idor"), endpoint)


def test_an_endpoint_long_enough_to_flood_the_log_is_refused() -> None:
    with pytest.raises(ValueError, match="at most"):
        playbooks.as_steps(playbooks.get("idor"), "/" + "a" * playbooks.MOST_ENDPOINT)
