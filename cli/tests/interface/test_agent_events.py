"""The event stream, fed with output recorded from Claude Code 2.1.346 and codex-cli 0.169.0."""

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from securityvalley.interface.agent_events import (
    resume_command,
    stop_agent,
    stream_agent,
    stream_command,
)
from securityvalley.interface.own_agent import AgentError


RECORDED = Path(__file__).parent


def fake(tmp_path: Path, name: str, body: str) -> list[str]:
    """A program with the agent's name, since the name decides how its output is read."""
    program = tmp_path / name
    # A #! line cannot hold a path with a space, so the fake uses the system's Python.
    program.write_text(f"#!/usr/bin/env python3\nimport json, sys, time\n{body}\n")
    program.chmod(0o755)
    return [str(program)]


def replay(tmp_path: Path, name: str) -> list[dict[str, Any]]:
    body = f"sys.stdout.write(open({str(RECORDED / f'{name}_output.jsonl')!r}).read())"
    return list(stream_agent(fake(tmp_path, name, body), tmp_path, dict(os.environ)))


@pytest.mark.parametrize("name", ["claude", "codex"])
def test_real_output_becomes_the_same_events(tmp_path: Path, name: str) -> None:
    events = replay(tmp_path, name)
    assert events[0]["kind"] == "session"
    assert events[-1] == {"kind": "done", "ok": True, "error": None}

    started = [e for e in events if e["kind"] == "tool_start"][:2]
    assert [e["tool"] for e in started] == ["terminal_execute"] * 2
    assert [e["args"]["command"] for e in started] == ["echo hello-sv", "ls /nonexistent-sv"]
    ended = {e["id"]: e for e in events if e["kind"] == "tool_end"}
    assert [ended[e["id"]]["ok"] for e in started] == [True, False]
    assert "hello-sv" in ended[started[0]["id"]]["output"]

    assert any(e["kind"] == "message" for e in events)
    (usage,) = [e for e in events if e["kind"] == "usage"]
    assert usage["input_tokens"] > usage["cached_tokens"] > 0
    assert usage["output_tokens"] > 0


def test_findings_appear_once_even_when_the_file_is_rewritten(tmp_path: Path) -> None:
    one = json.dumps({"type": "finding", "title": "One", "severity": "high"})
    two = json.dumps({"type": "finding", "title": "Two", "severity": "low"})
    step = "print(json.dumps({'type': 'turn.started'}), flush=True); time.sleep(0.2)"
    body = (
        f"open('results.jsonl', 'w').write({one!r} + '\\n'); {step}\n"
        f"open('results.jsonl', 'w').write({one!r} + '\\n' + {two!r}); {step}\n"
        "print(json.dumps({'type': 'turn.completed'}))"
    )
    events = list(stream_agent(fake(tmp_path, "codex", body), tmp_path, dict(os.environ)))
    assert [e["title"] for e in events if e["kind"] == "finding"] == ["One", "Two"]
    assert events[-1]["ok"]


def test_stop_ends_the_agent_and_what_it_started(tmp_path: Path) -> None:
    body = (
        "import subprocess\n"
        "child = subprocess.Popen(['sleep', '60'])\n"
        "print(json.dumps({'type': 'thread.started', 'thread_id': str(child.pid)}), flush=True)\n"
        "time.sleep(60)"
    )
    started: list[Any] = []
    stream = stream_agent(fake(tmp_path, "codex", body), tmp_path, dict(os.environ), started.append)
    child = int(next(stream)["id"])
    before = time.monotonic()
    stop_agent(started[0])
    assert list(stream) == [{"kind": "done", "ok": False, "error": "Stopped"}]
    assert time.monotonic() - before < 10
    time.sleep(0.2)
    status = Path(f"/proc/{child}/status")
    assert not status.exists() or "Z (zombie)" in status.read_text()


def test_a_crash_or_strange_output_is_not_reported_as_success(tmp_path: Path) -> None:
    body = (
        "print('not json'); print('[]')\n"
        "print(json.dumps({'type': 'item.completed', 'item': 5})); sys.exit(3)"
    )
    events = list(stream_agent(fake(tmp_path, "codex", body), tmp_path, dict(os.environ)))
    assert [e["kind"] for e in events] == ["done"]
    assert not events[0]["ok"]
    assert "not json" in (tmp_path / "agent.log").read_text()

    (missing,) = stream_agent([str(tmp_path / "gone" / "codex")], tmp_path, {})
    assert not missing["ok"]


def test_claude_needs_an_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: f"/bin/{name}")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("SECURITYVALLEY_DEV_CLAUDE_PLAN", raising=False)
    with pytest.raises(AgentError, match="ANTHROPIC_API_KEY"):
        stream_command("claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    command = resume_command("claude", "abc", "go on", model="claude-haiku-5-5")
    assert command[command.index("--resume") + 1] == "abc"
    resumed = resume_command("codex", "abc", "go on")
    assert resumed[1:3] == ["exec", "resume"]
    assert resumed[-2:] == ["abc", "go on"]
