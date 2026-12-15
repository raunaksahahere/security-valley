"""The whole `scan --agent` loop against the demo shop, with a script standing in for the agent."""

import json
import os
import shlex
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from securityvalley.interface.own_agent import (
    AgentError,
    agent_command,
    collect,
    scan_with_own_agent,
)
from securityvalley.memory import AssetMemory, MemorySession


INJECTION = "/search?q=%27%20OR%201%3D1--%20"
REAL = {
    "type": "finding",
    "title": "SQL injection in search",
    "severity": "high",
    "category": "sql-injection",
    "endpoint": "GET /search",
    "check": {"path": INJECTION, "expect_status": 200, "expect_contains": "Jute bag"},
}


@pytest.fixture
def scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, remember: Callable[..., AssetMemory]
) -> Callable[..., tuple[int, AssetMemory, Path]]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENIFFY_API_KEY", "test-key")

    def run(url: str, name: str, *lines: Any) -> tuple[int, AssetMemory, Path]:
        text = "\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines)
        script = tmp_path / f"{name}.py"
        script.write_text(
            "import os, pathlib\n"
            "assert pathlib.Path('task.md').exists()\n"
            "pathlib.Path('env').write_text(' '.join(os.environ))\n"
            f"pathlib.Path('results.jsonl').write_text({text!r})\n"
        )
        memory = remember(url, name)
        target = {"type": "web_application", "details": {"target_url": url}, "original": url}
        code = scan_with_own_agent(
            f"{shlex.quote(sys.executable)} {shlex.quote(str(script))} {{prompt}}",
            [target],
            name,
            MemorySession([memory]),
        )
        return code, memory, tmp_path / "securityvalley_runs" / name

    return run


def test_a_bug_is_remembered_fixed_and_caught_coming_back(
    shop: Callable[[int], str], scan: Callable[..., Any]
) -> None:
    code, memory, _ = scan(shop(1), "one", REAL)
    assert code == 2
    assert [f.status for f in memory.findings()] == ["open"]

    # From here the agent reports nothing: the replay alone has to notice.
    code, memory, run_dir = scan(shop(2), "two", "")
    assert code == 0
    assert [f.status for f in memory.findings()] == ["fixed"]
    task = (run_dir / "task.md").read_text()
    assert "SQL injection in search" in task
    assert "record_retest" not in task
    assert "seconds ago" in task
    assert "SQL injection in search: fixed" in task

    code, memory, _ = scan(shop(3), "three", "")
    assert code == 2
    assert [f.status for f in memory.findings()] == ["regressed"]


def test_unproven_and_broken_lines_are_not_saved(
    shop: Callable[[int], str], scan: Callable[..., Any]
) -> None:
    invented = {**REAL, "title": "Made up", "category": "rce"}
    invented["check"] = {"path": "/", "expect_contains": "uid=0(root)"}
    outside = {**REAL, "category": "ssrf"}
    outside["check"] = {"path": "//evil.test/", "expect_status": 200}
    chosen_status = {**REAL, "category": "xss", "status": "accepted_risk"}
    dead_end = {"type": "dead_end", "area": "GET /product", "attempted": "UNION", "reason": "cast"}
    _, memory, _ = scan(
        shop(1),
        "one",
        invented,
        outside,
        chosen_status,
        "not json",
        "[]",
        '{"type": []}',
        dead_end,
        REAL,
    )
    assert [f.title for f in memory.findings()] == ["SQL injection in search"]
    assert len(memory.dead_ends()) == 1


def test_the_agent_does_not_get_the_memory_key(
    shop: Callable[[int], str], scan: Callable[..., Any]
) -> None:
    _, _, run_dir = scan(shop(2), "one", "")
    names = (run_dir / "env").read_text().split()
    assert "PATH" in names
    assert "GENIFFY_API_KEY" not in names
    assert "GENIFFY_API_KEY" in os.environ


def test_agent_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: f"/bin/{name}")
    claude = agent_command("claude", ["/code"], non_interactive=False)
    assert claude[0] == "/bin/claude"
    assert claude[-2:] == ["--add-dir", "/code"]
    assert agent_command("codex", [], non_interactive=True)[:2] == ["/bin/codex", "exec"]
    with pytest.raises(AgentError, match="interactively"):
        agent_command("claude", [], non_interactive=True)
    with pytest.raises(AgentError, match="prompt"):
        agent_command("something", [], non_interactive=False)


def test_a_follow_up_saves_only_what_is_new(
    tmp_path: Path, shop: Callable[[int], str], remember: Callable[..., AssetMemory]
) -> None:
    session = MemorySession([remember(shop(1))])
    results = tmp_path / "results.jsonl"
    results.write_text(json.dumps(REAL) + "\n")
    first = collect(results, session)
    assert (len(first.findings), first.lines) == (1, 1)

    with results.open("a") as f:
        f.write(json.dumps({**REAL, "title": "IDOR", "category": "idor"}) + "\n")
    second = collect(results, session, first.lines)
    assert [f.title for f in second.findings] == ["IDOR"]
    assert collect(results, session, second.lines).findings == []


def test_codex_network_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    from securityvalley.interface import agent_events
    from securityvalley.interface.own_agent import NETWORK_ENV

    monkeypatch.setattr("shutil.which", lambda name: f"/bin/{name}")
    monkeypatch.delenv(NETWORK_ENV, raising=False)
    for command in (
        agent_command("codex", [], non_interactive=True),
        agent_events.stream_command("codex"),
    ):
        assert "sandbox_workspace_write.network_access=false" in command
        assert 'sandbox_mode="workspace-write"' in command

    monkeypatch.setenv(NETWORK_ENV, "1")
    for command in (
        agent_command("codex", [], non_interactive=False),
        agent_events.stream_command("codex"),
    ):
        assert "sandbox_workspace_write.network_access=true" in command
