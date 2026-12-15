"""The playbook library: fixed in the repository, and safe to hand to an agent."""

import json
import re
from urllib.parse import unquote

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


def test_a_parameter_the_agent_chose_reaches_the_request() -> None:
    steps = playbooks.as_steps(playbooks.get("sql-injection"), "/search?q=", {"marker": "zq7v"})
    assert "zq7v" in steps[0]["request"]["path"]
    assert steps[0]["request"]["expect_status"] == 200


def test_the_injection_proof_is_something_only_a_database_could_write() -> None:
    """Arithmetic and joined pieces cannot come from a page echoing the request back."""
    steps = playbooks.as_steps(playbooks.get("sql-injection"), "/search?q=", {"marker": "zq7v"})
    proofs = {step["request"]["expect_contains"] for step in steps if step["kind"] == "proof"}
    assert proofs == {"1338337", "svprobe"}
    assert all("1338337" not in step["request"]["path"] for step in steps)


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


def test_no_proof_can_be_matched_by_an_echo_of_its_own_request() -> None:
    """The worst false positive: a sound page that quotes your payload back at you.

    A search page saying "no results for <payload>" would match any oracle carried in the
    payload, so a proof must be something only the asset itself could have written.
    """
    for book in playbooks.PLAYBOOKS:
        for given in (None, {param.name: "zq7v" for param in book.params if param.marker}):
            for step in playbooks.as_steps(book, "/x", given or None):
                if step["kind"] != "proof":
                    continue
                request = step["request"]
                echoed = unquote(unquote(request["path"])) + (request.get("body") or "")
                proof = request.get("expect_contains")
                assert not proof or proof not in echoed, f"{book.name} step {step['step']}"


def test_a_parameter_is_held_to_the_same_rule_as_the_endpoint() -> None:
    """The values are the agent's too, and they land in the path."""
    for value in ("\\evil.example", "x\t/evil", "1#fragment", "a b"):
        with pytest.raises(ValueError, match="endpoint must"):
            playbooks.as_steps(playbooks.get("idor"), "/orders/", {"id_mine": value})


def test_an_oracle_the_agent_supplies_is_refused_when_it_would_be_redacted() -> None:
    """Saved, it would become [redacted] and the finding would read fixed for ever."""
    with pytest.raises(ValueError, match="redacted"):
        playbooks.as_steps(playbooks.get("idor"), "/orders/", {"text_mine": "session=abc123def"})
    playbooks.as_steps(playbooks.get("idor"), "/orders/", {"text_mine": "asha@shop.test"})


def test_the_encoded_traversal_step_really_is_encoded_twice() -> None:
    """Encoded once it must still hide the dots, or a filter on '..' catches it."""
    steps = playbooks.as_steps(playbooks.get("path-traversal"), "/f?n=")
    path = steps[2]["request"]["path"]
    assert ".." not in unquote(path)
    assert unquote(unquote(path)) == "/f?n=../config/shop.env"


def test_a_value_holding_a_quote_cannot_reshape_a_json_body() -> None:
    steps = playbooks.as_steps(playbooks.get("nosql-injection"), "/login", {"account": 'a"x'})
    body = steps[0]["request"]["body"]
    assert json.loads(body)["email"] == 'a"x'


def test_a_value_longer_than_the_cap_is_refused_even_when_it_only_reaches_a_body() -> None:
    book = playbooks.get("nosql-injection")
    with pytest.raises(ValueError, match="at most"):
        playbooks.as_steps(book, "/login", {"account": "a" * (playbooks.MOST_VALUE + 1)})
    assert playbooks.as_steps(book, "/login", {"account": "a" * playbooks.MOST_VALUE})
