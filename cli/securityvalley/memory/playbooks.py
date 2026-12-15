"""Vetted probe sequences an agent can run against an asset it is allowed to test.

A playbook is data, never code. Security Valley does not run one and does not send it
anywhere: the agent that asked for it sends the requests itself, from its own machine,
against the single target it was given. The library below is fixed in this repository,
so nothing a target answers can add a step, change an oracle or widen the scope.

An oracle must be something the agent can predict for the asset in front of it. Where
that is a constant the agent chooses, the step asks the target to echo it back, which
works against any asset. Where it has to be the asset's own content, the playbook takes
it as a parameter, and the defaults are the demo shop's so the showcase runs as it is.
An oracle holding another asset's content would never match, and a step that cannot
match reports a vulnerable asset as sound: the one failure worth designing against.

Each step becomes a ReplayCheck, the same shape the retest tool hands out, so a step
that confirms something can be saved as a finding's proof without being rewritten.
"""

import json
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .models import ReplayCheck
from .redact import redact
from .replay import SAFE_METHODS


@dataclass(frozen=True)
class Param:
    """Something the agent fills in, because only it knows the asset."""

    name: str
    describe: str
    default: str = ""
    marker: bool = False


@dataclass(frozen=True)
class Step:
    """One request, written as what to append to an endpoint the agent picked.

    payload, body and proof may hold {name} placeholders, filled from the params.
    """

    purpose: str
    payload: str
    confirms: str
    proof: str | None = None
    status: int | None = None
    method: str = "GET"
    body: str | None = None
    baseline: bool = False

    def check(self, endpoint: str, values: dict[str, str]) -> ReplayCheck:
        """The request itself, once the agent has said where to send it and with what."""
        return ReplayCheck(
            method=self.method,
            path=endpoint + _fill(self.payload, values),
            body=_fill(self.body, values),
            expect_status=self.status,
            expect_contains=_fill(self.proof, values),
        )


@dataclass(frozen=True)
class Playbook:
    """A short, ordered set of requests for one weakness class."""

    name: str
    title: str
    category: str
    severity: str
    applies_to: str
    steps: tuple[Step, ...]
    stop_rules: tuple[str, ...]
    params: tuple[Param, ...] = field(default_factory=tuple)


def _fill(text: str | None, values: dict[str, str]) -> str | None:
    if text is None:
        return None
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return text


# Oracles are chosen so a fixed route answers 200, 400 or 403 rather than 404 or 5xx,
# which prove nothing, and so none of them looks like a secret: redact() rewrites
# anything that does, and a rewritten oracle would never match again.
PLAYBOOKS: tuple[Playbook, ...] = (
    Playbook(
        name="template-injection",
        title="Server-side template injection",
        category="ssti",
        severity="high",
        applies_to="A parameter whose value is shown back inside a page: messages, names, "
        "greetings, gift cards, email previews. Aim it at the parameter, as /card?msg=",
        params=(
            Param(
                "marker",
                "A short word of your own, letters and digits, that the asset would never "
                "print by itself. It only has to come back unchanged.",
                default="svprobe",
                marker=True,
            ),
        ),
        steps=(
            Step(
                "See the value come back unchanged, so a later change means something.",
                "{marker}",
                "The parameter is reflected, so it is worth testing.",
                proof="{marker}",
                baseline=True,
            ),
            Step(
                "Ask the template to do arithmetic that no echo could do.",
                "%7B%7B1337*1001%7D%7D",
                "The server evaluated the expression: the value reaches a template engine.",
                proof="1338337",
            ),
            Step(
                "Try the other common syntax before deciding which engine it is.",
                "%24%7B1337*1001%7D",
                "An expression language evaluated it, so report the syntax that worked.",
                proof="1338337",
            ),
        ),
        stop_rules=(
            "Arithmetic is enough to confirm it. Stop there and report.",
            "Do not read files, list the environment or run commands to show impact.",
            "If only the braces come back, the output is escaped and there is no finding.",
        ),
    ),
    Playbook(
        name="path-traversal",
        title="Path traversal in a file parameter",
        category="path-traversal",
        severity="high",
        applies_to="A parameter naming a file to read, download, include or render, "
        "as /files?name=",
        params=(
            Param(
                "known_file",
                "A file name the route is meant to serve, so the control step can prove the "
                "route works.",
                default="logo.txt",
            ),
            Param("known_text", "Text that known_file contains.", default="Para Shop"),
            Param(
                "outside_file",
                "A file just outside the served directory, as a relative path. Pick something "
                "dull: a config or a readme, never a key or a password file.",
                default="../config/shop.env",
            ),
            Param(
                "outside_text",
                "Text that outside_file contains and the served files do not. It must not "
                "look like a secret.",
                default="internal config",
            ),
        ),
        steps=(
            Step(
                "Read a file the route is meant to serve, as the control.",
                "{known_file}",
                "The route serves files, so the parameter is a file name.",
                proof="{known_text}",
                baseline=True,
            ),
            Step(
                "Step outside the served directory, the plainest form first.",
                "{outside_file}",
                "The name was not confined to its own directory.",
                proof="{outside_text}",
            ),
            Step(
                "Try the same name encoded, in case only the literal dots are filtered.",
                "{outside_file_2x}",
                "Decoding happens after the check, so the filter can be stepped around.",
                proof="{outside_text}",
            ),
        ),
        stop_rules=(
            "One file outside the intended directory confirms it. Do not walk the disk.",
            "Never fetch /etc/shadow, private keys or anything whose contents are a secret.",
            "A 404 proves nothing: the file may simply not be there.",
            "If the control step fails, the route is not serving files and the run says nothing.",
        ),
    ),
    Playbook(
        name="open-redirect",
        title="Open redirect in a continue parameter",
        category="open-redirect",
        severity="medium",
        applies_to="A parameter holding where to go next: next, return, redirect, continue, "
        "url, back. Common right after sign-in, as /go?next=",
        steps=(
            Step(
                "Send it somewhere on the site itself, as the control.",
                "%2Faccount",
                "The parameter steers the redirect, so it is worth testing.",
                proof="/account",
                baseline=True,
            ),
            Step(
                "Point it at a domain the site cannot own.",
                "https%3A%2F%2Fexample.invalid%2F",
                "An off-site address was accepted: the redirect is open.",
                proof='href="https://example.invalid',
            ),
            Step(
                "Try a scheme-relative address, which some checks miss.",
                "%2F%2Fexample.invalid",
                "The host is attacker-chosen even though the value starts with a slash.",
                proof='href="//example.invalid',
            ),
        ),
        stop_rules=(
            "Use example.invalid. It can never belong to anyone.",
            "Do not chain this into a phishing page or a real sign-in flow.",
            "These oracles read the link in the body, which is what a saved proof can check. "
            "Frameworks differ: some send an empty body, some word it without a link. If the "
            "asset redirects off-site but no step matches, read the Location header yourself "
            "and report that, saying the proof could not be saved as a replayable check.",
        ),
    ),
    Playbook(
        name="sql-injection",
        title="SQL injection in a search or filter parameter",
        category="sql-injection",
        severity="critical",
        applies_to="A parameter that search, filter or lookup results depend on, as /search?q=",
        params=(
            Param(
                "marker",
                "A short word of your own, letters and digits, for the baseline search only. "
                "The proof steps ask the database for arithmetic instead, so that what proves "
                "the bug is something only the database could have written.",
                default="svprobe",
                marker=True,
            ),
        ),
        steps=(
            Step(
                "Search for your own word, as the control.",
                "{marker}",
                "The route answers and the parameter is a search term.",
                status=200,
                baseline=True,
            ),
            Step(
                "Ask the query for arithmetic, with one column.",
                "%27%20UNION%20SELECT%201337*1001--%20",
                "The database did the arithmetic: the value is part of the statement.",
                proof="1338337",
            ),
            Step(
                "The same with two columns, since the count has to match.",
                "%27%20UNION%20SELECT%201337*1001%2CNULL--%20",
                "The database did the arithmetic: the value is part of the statement.",
                proof="1338337",
            ),
            Step(
                "And with three columns.",
                "%27%20UNION%20SELECT%201337*1001%2CNULL%2CNULL--%20",
                "The database did the arithmetic: the value is part of the statement.",
                proof="1338337",
            ),
            Step(
                "Join two pieces, for a column the database will only give as text.",
                "%27%20UNION%20SELECT%20%27sv%27%7C%7C%27probe%27%2CNULL--%20",
                "The database joined the pieces, which an echo of your request cannot do.",
                proof="svprobe",
            ),
        ),
        stop_rules=(
            "Arithmetic the database did is the proof. Never read a real table to show impact.",
            "No stacked statements, no writes, and no time-based payloads.",
            "A broken quote often answers 500, which proves nothing on its own and is not "
            "worth saving as a check. Note the error in the report and let a UNION step prove it.",
            "If no step matches, say the injection was not confirmed rather than guessing.",
        ),
    ),
    Playbook(
        name="idor",
        title="Object reference with no ownership check",
        category="idor",
        severity="high",
        applies_to="A path or parameter carrying one person's record, as /orders/ or /invoice?id=",
        params=(
            Param("id_mine", "The id of a record belonging to an account you own.", default="1"),
            Param(
                "text_mine",
                "Something your own record shows, so the control step proves the route works "
                "and your session is valid. Never a password, token or session value.",
                default="asha@shop.test",
            ),
            Param(
                "id_other",
                "A neighbouring id. Use a second account you also own wherever you can.",
                default="2",
            ),
            Param(
                "text_other",
                "Something that record shows and yours does not.",
                default="ravi@shop.test",
            ),
        ),
        steps=(
            Step(
                "Read your own record, as the control.",
                "{id_mine}",
                "The route returns a record for an id, and your session works.",
                proof="{text_mine}",
                baseline=True,
            ),
            Step(
                "Ask for the neighbouring id.",
                "{id_other}",
                "A record that is not yours came back with no ownership check.",
                proof="{text_other}",
            ),
        ),
        stop_rules=(
            "Two records are enough: your own and one neighbour.",
            "Use a second account you own. Do not read a real person's record to prove it.",
            "Do not enumerate the range, and do not keep what the other record held.",
            "Report the ids as a pattern, never the personal data inside them.",
            "A fix often answers 404, which counts as inconclusive rather than fixed today.",
        ),
    ),
    Playbook(
        name="nosql-injection",
        title="Operator injection in a JSON login or filter",
        category="nosql-injection",
        severity="critical",
        applies_to="A JSON endpoint whose values become a query object: document-database "
        "logins, filters and search bodies. Aim it at the path, as /api/login. Not for a "
        "SQL-backed asset, and not demonstrated by the demo shop, which uses SQLite.",
        params=(
            Param(
                "account",
                "An account you own, named the way the endpoint expects.",
                default="asha@shop.test",
            ),
            Param(
                "refused_text",
                "Something the answer shows when the credentials are wrong, so the control "
                "step proves the endpoint is judging them.",
                default="wrong email or password",
            ),
            Param(
                "accepted_text",
                "Something the answer shows only once a sign-in succeeds. Never the session "
                "value itself.",
                default="signed_in",
            ),
        ),
        steps=(
            Step(
                "Send the normal shape with a wrong value, as the control.",
                "",
                "The endpoint takes JSON and refuses a wrong value.",
                proof="{refused_text}",
                method="POST",
                baseline=True,
                body='{"email": "{account_json}", "password": "wrong-on-purpose"}',
            ),
            Step(
                "Send an operator object where the value belongs.",
                "",
                "An operator was accepted in place of a value: the filter can be rewritten.",
                proof="{accepted_text}",
                method="POST",
                body='{"email": "{account_json}", "password": {"$ne": null}}',
            ),
        ),
        stop_rules=(
            "Use an account you own. Never sign in as anyone else.",
            "The control and the operator step together are the proof. Read no records.",
            "No $where loops, and no regexes walked character by character.",
        ),
    ),
)

_BY_NAME = {playbook.name: playbook for playbook in PLAYBOOKS}


def names() -> list[str]:
    """Every playbook this build offers."""
    return [playbook.name for playbook in PLAYBOOKS]


def get(name: str) -> Playbook:
    """One playbook by name. An unknown name is refused, never guessed."""
    try:
        return _BY_NAME[name]
    except KeyError:
        raise ValueError(f"No playbook named {name!r}. There is: {', '.join(names())}.") from None


MOST_VALUE = 200


def settings(playbook: Playbook, given: dict[str, str] | None = None) -> dict[str, str]:
    """What each parameter will be, taking the agent's value where it gave one."""
    given = given or {}
    unknown = set(given) - {param.name for param in playbook.params}
    if unknown:
        takes = ", ".join(param.name for param in playbook.params) or "nothing"
        raise ValueError(
            f"{playbook.name} has no parameter {', '.join(sorted(unknown))}. It takes: {takes}."
        )
    values = {}
    for param in playbook.params:
        value = given.get(param.name) or param.default
        if not value:
            raise ValueError(f"{playbook.name} needs {param.name}: {param.describe}")
        # The endpoint check caps a path, but a value can land in a body instead.
        if len(value) > MOST_VALUE:
            raise ValueError(f"{param.name} must be at most {MOST_VALUE} characters")
        values[param.name] = value
    # Two safe spellings of each value, so a playbook never has to build them by hand.
    # _2x percent-encodes every character twice, so a filter reading the name once still
    # sees %2E%2E%2F and only the second decode turns it back into "../"; encoding the
    # separators alone would leave the dots in plain sight. _json is escaped for a JSON
    # body, so a value holding a quote cannot reshape the request around it.
    for name, value in list(values.items()):
        values[f"{name}_2x"] = "".join(f"%25{byte:02X}" for byte in value.encode())
        values[f"{name}_json"] = json.dumps(value)[1:-1]
    return values


MOST_ENDPOINT = 300


def _check_endpoint(endpoint: str) -> None:
    r"""The endpoint comes from the agent, so hold it to the rule a saved proof is held to.

    Appending to base_url is only one of the ways a client builds the address. A browser or
    any WHATWG parser turns a backslash into a slash and strips tabs and newlines, so
    "/\evil.example" and "/<tab>/evil.example" both become another host. Everything after a
    "#" is never sent, which would quietly drop the payload instead of testing it.
    """
    if len(endpoint) > MOST_ENDPOINT:
        raise ValueError(f"endpoint must be at most {MOST_ENDPOINT} characters")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in endpoint):
        raise ValueError("endpoint must hold no spaces, tabs, newlines or control characters")
    if "\\" in endpoint or "#" in endpoint:
        raise ValueError("endpoint must hold no backslash and no '#'")
    parts = urlsplit(endpoint)
    if parts.scheme or parts.netloc or not endpoint.startswith("/") or endpoint.startswith("//"):
        # "//host" is a path by the letter and another server in practice.
        raise ValueError("endpoint must be a path on the target, such as /search?q=")


def as_steps(
    playbook: Playbook, endpoint: str, given: dict[str, str] | None = None
) -> list[dict[str, object]]:
    """The playbook as plain data, with a warning on any request that may change data.

    The endpoint comes from the agent, so it is held to the same rule as a saved proof:
    a path on the target and nothing else.
    """
    _check_endpoint(endpoint)
    values = settings(playbook, given)
    for step in playbook.steps:
        if not oracle_survives_redaction(step, values):
            # Saving this proof would store it as [redacted], and it would never match
            # again, so the finding would read fixed for ever after.
            raise ValueError(
                f"the value given for {playbook.name} makes an oracle that looks like a "
                "secret, which is redacted when it is saved and would then never match. "
                "Give something duller that the answer also shows."
            )
    out: list[dict[str, object]] = []
    for number, step in enumerate(playbook.steps, start=1):
        check = step.check(endpoint, values)
        # The parameters are the agent's too, and they land in the path, so the whole path
        # has to pass the same rule the endpoint did.
        _check_endpoint(check.path)
        sending: dict[str, object] = {
            "step": number,
            "purpose": step.purpose,
            "request": check.model_dump(exclude_none=True),
            "confirms": step.confirms,
            "kind": "baseline" if step.baseline else "proof",
        }
        if check.method not in SAFE_METHODS:
            sending["warning"] = (
                f"{check.method} may change data on the target. Ask the person first."
            )
        out.append(sending)
    return out


def oracle_survives_redaction(step: Step, values: dict[str, str]) -> bool:
    """Whether a step's oracle would still match after redact() runs on a saved proof."""
    proof = _fill(step.proof, values)
    return proof is None or redact(proof) == proof
