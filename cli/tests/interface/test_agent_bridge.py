import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from securityvalley.interface.agent_bridge import AGENT_ID, OwnAgentRun, TracerFeed
from securityvalley.telemetry.tracer import Tracer


@dataclass
class _Found:
    title: str
    severity: str = "high"
    endpoint: str = "GET /search"
    details: str = "proof"


@dataclass
class _Outcome:
    findings: list[_Found] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)


def _collect(path: Path, _session: Any) -> _Outcome:
    outcome = _Outcome()
    for line in path.read_text().splitlines():
        data = json.loads(line)
        if data.get("bad"):
            outcome.rejected.append(data["title"])
        else:
            outcome.findings.append(_Found(data["title"]))
    return outcome


@pytest.fixture
def tracer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tracer:
    monkeypatch.chdir(tmp_path)
    return Tracer("bridge-test")


def _run(
    tracer: Tracer, tmp_path: Path, turns: list[list[dict[str, Any]]], **kw: Any
) -> OwnAgentRun:
    """An agent whose every turn yields the next list of events and may write results."""
    commands: list[list[str]] = []

    def stream(command: list[str], cwd: Path, _env: dict[str, str], on_start: Any) -> Any:
        commands.append(command)
        on_start(None)
        for event in turns[len(commands) - 1]:
            if event["kind"] == "write":
                with (cwd / "results.jsonl").open("a") as f:
                    f.write(json.dumps(event["line"]) + "\n")
            else:
                yield event

    run = OwnAgentRun(
        tracer=tracer, command=["agent"], run_dir=tmp_path, stream=stream, collect=_collect, **kw
    )
    run.commands = commands  # type: ignore[attr-defined]
    return run


def test_events_become_what_the_screen_draws(tracer: Tracer) -> None:
    feed = TracerFeed(tracer)
    tracer.log_agent_creation(AGENT_ID, "Claude Code", "task")
    for event in [
        {"kind": "message", "text": "Looking at /search"},
        {
            "kind": "tool_start",
            "id": "t1",
            "tool": "terminal_execute",
            "args": {"command": "curl x"},
        },
        {"kind": "tool_end", "id": "t1", "ok": True, "output": "200"},
        {
            "kind": "tool_start",
            "id": "t2",
            "tool": "terminal_execute",
            "args": {"command": "sleep"},
        },
        {"kind": "usage", "input_tokens": 1200, "output_tokens": 80, "cost": 0.01},
        {"kind": "session", "id": "abc"},
        {"kind": "something_new"},
        {"kind": "done", "ok": True},
    ]:
        feed.apply(event)
    feed.close_open_tools()

    assert [m["content"] for m in tracer.chat_messages] == ["Looking at /search"]
    first, second = tracer.tool_executions.values()
    assert (first["args"], first["status"], first["result"]) == (
        {"command": "curl x"},
        "completed",
        {"output": "200"},
    )
    assert second["status"] == "failed"
    assert tracer.get_total_llm_stats()["total_tokens"] == 1280
    assert (feed.session_id, feed.ok) == ("abc", True)


def test_findings_are_saved_once_and_follow_ups_resume(tracer: Tracer, tmp_path: Path) -> None:
    first = [
        {"kind": "session", "id": "s1"},
        {"kind": "write", "line": {"title": "SQL injection"}},
        {"kind": "write", "line": {"title": "made up", "bad": True}},
        {"kind": "done", "ok": True},
    ]
    second = [{"kind": "write", "line": {"title": "XSS"}}, {"kind": "done", "ok": True}]
    run = _run(tracer, tmp_path, [first, second], resume=lambda sid, msg: ["resume", sid, msg])

    run.start()
    assert run.finished.wait(5)
    assert tracer.agents[AGENT_ID]["status"] == "waiting"
    run.send("Now check the login form")
    run.wait(5)
    assert run.finished.wait(5)

    assert run.commands == [["agent"], ["resume", "s1", "Now check the login form"]]  # type: ignore[attr-defined]
    assert [r["title"] for r in tracer.vulnerability_reports] == ["SQL injection", "XSS"]
    assert any("Not saved: made up" in m["content"] for m in tracer.chat_messages)
    assert not list(tmp_path.glob(".results-*"))


def test_an_agent_that_cannot_resume_says_so(tracer: Tracer, tmp_path: Path) -> None:
    run = _run(tracer, tmp_path, [[{"kind": "done", "ok": True}]])
    run.start()
    assert run.finished.wait(5)
    assert tracer.agents[AGENT_ID]["status"] == "completed"
    run.send("hello")
    assert "cannot take follow-up" in tracer.chat_messages[-1]["content"]


def test_a_crashing_stream_marks_the_agent_failed(tracer: Tracer, tmp_path: Path) -> None:
    def stream(*_args: Any, **_kw: Any) -> Any:
        yield {"kind": "message", "text": "starting"}
        raise RuntimeError("bad JSON from the agent")

    run = OwnAgentRun(
        tracer=tracer, command=["x"], run_dir=tmp_path, stream=stream, collect=_collect
    )
    run.start()
    assert run.finished.wait(5)
    assert tracer.agents[AGENT_ID]["status"] == "failed"
    assert tracer.agents[AGENT_ID]["error_message"] == "bad JSON from the agent"


def test_stop_ends_the_agent_and_its_commands(tracer: Tracer, tmp_path: Path) -> None:
    started: list[subprocess.Popen[Any]] = []

    def stream(command: list[str], cwd: Path, _env: Any, on_start: Any) -> Any:
        process = subprocess.Popen(command, cwd=cwd, start_new_session=True)  # noqa: S603
        started.append(process)
        on_start(process)
        yield {"kind": "message", "text": "working"}
        code = process.wait()
        yield {"kind": "done", "ok": code == 0, "error": f"exit {code}"}

    child = "import subprocess, time; subprocess.Popen(['sleep', '60']); time.sleep(60)"
    run = OwnAgentRun(
        tracer=tracer,
        command=[sys.executable, "-c", child],
        run_dir=tmp_path,
        stream=stream,
        collect=_collect,
    )
    run.start()
    for _ in range(50):
        if tracer.chat_messages:
            break
        run.finished.wait(0.1)
    run.stop()
    assert run.finished.wait(5)
    assert tracer.agents[AGENT_ID]["status"] == "stopped"
    assert started[0].returncode is not None


def test_memory_catches_a_regression_before_the_agent_starts(
    tracer: Tracer, tmp_path: Path, remember: Any, shop: Any
) -> None:
    from securityvalley.memory import MemorySession
    from tests.memory.test_memory import injection

    remember(shop(1)).save_finding(injection())
    retest_on_fixed = remember(shop(2), run="release-2")
    _run(
        tracer, tmp_path, [[{"kind": "done", "ok": True}]], session=MemorySession([retest_on_fixed])
    ).replay_memory()
    session = MemorySession([remember(shop(3), run="release-3")])
    run = _run(tracer, tmp_path, [[{"kind": "done", "ok": True}]], session=session)

    run.replay_memory()

    replays = [t for t in tracer.tool_executions.values() if t["tool_name"] == "memory_replay"]
    assert [t["result"]["output"] for t in replays] == [
        "fixed: SQL injection in search",
        "regressed: SQL injection in search",
    ]
    assert [r["title"] for r in tracer.vulnerability_reports] == [
        "SQL injection in search (found again by replay)"
    ]
