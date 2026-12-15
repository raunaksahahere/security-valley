"""Shows the person's own coding agent in the full-screen UI.

own_agent.py builds the agent's command and checks what it reports, and agent_events.py turns
the agent's JSON output into small events. This module writes those events into the tracer,
which the UI already draws, and runs the agent on a thread so the screen stays live.

Everything the agent says may echo a hostile target. It is shown as text and never acted on.
"""

from __future__ import annotations

import logging
import os
import signal
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from securityvalley.memory import MemorySession, MemoryUnavailableError
from securityvalley.memory.replay import RetestResult, retest


if TYPE_CHECKING:
    import subprocess

    from securityvalley.telemetry.tracer import Tracer


logger = logging.getLogger(__name__)

AGENT_ID = "own-agent"
MEMORY_TOOL = "memory_replay"
REPORT_TOOL = "create_vulnerability_report"
_NAMES = {"claude": "Claude Code", "codex": "Codex"}

Event = dict[str, Any]
# stream_agent(command, cwd, env, on_start=...) from agent_events.py, or a fake in tests.
Stream = Callable[..., Iterator[Event]]
# collect(results, session) from own_agent.py: checks and saves what the agent wrote.
Collect = Callable[[Path, MemorySession | None], Any]


def agent_name(agent: str) -> str:
    return _NAMES.get(agent, agent.split()[0] if agent.strip() else "Agent")


class TracerFeed:
    """Writes one agent's events into the tracer."""

    def __init__(self, tracer: Tracer, agent_id: str = AGENT_ID) -> None:
        self.tracer = tracer
        self.agent_id = agent_id
        self.session_id: str | None = None
        self.ok: bool | None = None
        self.error = ""
        self._tools: dict[str, int] = {}

    def apply(self, event: Event) -> None:
        kind = event.get("kind")
        if kind == "message":
            text = str(event.get("text") or "").strip()
            if text:
                self.tracer.log_chat_message(content=text, role="assistant", agent_id=self.agent_id)
        elif kind == "tool_start":
            args = event.get("args")
            self._tools[str(event.get("id"))] = self.tracer.log_tool_execution_start(
                self.agent_id,
                str(event.get("tool") or "tool"),
                args if isinstance(args, dict) else {},
            )
        elif kind == "tool_end":
            execution = self._tools.pop(str(event.get("id")), None)
            if execution is not None:
                status = "completed" if event.get("ok", True) else "failed"
                output = {"output": str(event.get("output") or "")}
                self.tracer.update_tool_execution(execution, status, output)
        elif kind == "usage":
            self.tracer.add_external_usage(
                input_tokens=_number(event.get("input_tokens")),
                output_tokens=_number(event.get("output_tokens")),
                cost=float(event.get("cost") or 0.0),
            )
        elif kind == "session":
            self.session_id = str(event.get("id") or "") or None
        elif kind == "done":
            self.ok = bool(event.get("ok"))
            self.error = str(event.get("error") or "")

    def close_open_tools(self) -> None:
        """A tool still open when the agent exits never finished."""
        for execution in self._tools.values():
            self.tracer.update_tool_execution(execution, "failed", {"output": "The agent stopped."})
        self._tools.clear()


def _number(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


@dataclass
class OwnAgentRun:
    """One assessment by the person's agent, with follow-up turns from the chat box."""

    tracer: Tracer
    command: list[str]
    run_dir: Path
    stream: Stream
    collect: Collect
    session: MemorySession | None = None
    env: dict[str, str] = field(default_factory=dict)
    resume: Callable[[str, str], list[str]] | None = None
    # Writes task.md once memory is replayed, with what the replay already settled.
    write_task: Callable[[list[RetestResult]], None] | None = None
    name: str = "Agent"
    task: str = "Security assessment"

    feed: TracerFeed = field(init=False)
    finished: threading.Event = field(init=False, default_factory=threading.Event)
    _thread: threading.Thread | None = field(init=False, default=None)
    _process: subprocess.Popen[Any] | None = field(init=False, default=None)
    _queued: list[str] = field(init=False, default_factory=list)
    _busy: bool = field(init=False, default=False)
    _stopping: bool = field(init=False, default=False)
    _lines_seen: int = field(init=False, default=0)
    _lock: threading.Lock = field(init=False, default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.feed = TracerFeed(self.tracer)

    @property
    def results(self) -> Path:
        return self.run_dir / "results.jsonl"

    @property
    def running(self) -> bool:
        with self._lock:
            return self._busy

    def start(self) -> None:
        self.tracer.log_agent_creation(AGENT_ID, self.name, self.task)
        replayed = self.replay_memory()
        # After the replay, so the agent is told what is true now.
        if self.write_task:
            self.write_task(replayed)
        with self._lock:
            self._launch(self.command)

    def replay_memory(self) -> list[RetestResult]:
        """Retest what memory holds before the agent starts: no AI, seconds, and shown first."""
        replayed: list[RetestResult] = []
        if self.session is None:
            return replayed
        for memory in self.session.memories:
            if memory.asset.base_url is None:
                continue
            execution = self.tracer.log_tool_execution_start(
                AGENT_ID, MEMORY_TOOL, {"target": memory.asset.base_url}
            )
            try:
                results = retest(memory)
            except (MemoryUnavailableError, OSError, ValueError) as e:
                self.tracer.update_tool_execution(execution, "failed", {"output": str(e)})
                continue
            replayed += results
            lines = []
            for result in results:
                lines.append(f"{result.after.replace('_', ' ')}: {result.finding.title}")
                if result.outcome == "vulnerable":
                    self._report(
                        f"{result.finding.title} (found again by replay)",
                        result.finding.severity,
                        f"{result.finding.endpoint}\n\n{result.evidence}",
                    )
            output = "\n".join(lines) or "Nothing remembered to replay."
            self.tracer.update_tool_execution(execution, "completed", {"output": output})
        return replayed

    def send(self, message: str) -> None:
        """A message from the chat box. While the agent works it waits for the turn to end."""
        with self._lock:
            if self._busy:
                self._queued.append(message)
                self._note("Sent to the agent when it finishes this turn.")
                return
            session_id = self.feed.session_id
            if self.resume is None or session_id is None:
                self._note("This agent cannot take follow-up messages.")
                return
            self._stopping = False
            self._launch(self.resume(session_id, message))

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            self._queued.clear()
            process = self._process
        if process is None:
            return
        self.tracer.update_agent_status(AGENT_ID, "stopping")
        try:
            # The agent runs in its own session, so this also stops the commands it started.
            os.killpg(process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            process.terminate()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _launch(self, command: list[str]) -> None:
        """Start a turn. The caller holds the lock."""
        self._busy = True
        self.finished.clear()
        self.tracer.update_agent_status(AGENT_ID, "running")
        self._thread = threading.Thread(target=self._run, args=(command,), daemon=True)
        self._thread.start()

    def _started(self, process: subprocess.Popen[Any]) -> None:
        with self._lock:
            self._process = process
            stop_now = self._stopping
        if stop_now:
            self.stop()

    def _run(self, command: list[str]) -> None:
        self.feed.ok, self.feed.error = None, ""
        try:
            for event in self.stream(command, self.run_dir, self.env, on_start=self._started):
                self.feed.apply(event)
        except Exception as e:  # An agent that crashes must not take the screen with it.
            logger.exception("The agent's stream failed")
            self.feed.ok, self.feed.error = False, str(e)
        finally:
            self.feed.close_open_tools()
            self._collect_new()
            with self._lock:
                self._process = None
                queued, self._queued = self._queued, []
                session_id = self.feed.session_id
                again = bool(queued and not self._stopping and self.resume and session_id)
                if again:
                    self._launch(self.resume(session_id, "\n\n".join(queued)))  # type: ignore[arg-type, misc]
                else:
                    self._busy = False
                    status = self._end_status(self._stopping)
            if not again:
                self.tracer.update_agent_status(AGENT_ID, status, self.feed.error or None)
                self.finished.set()

    def _end_status(self, stopping: bool) -> str:
        if stopping:
            return "stopped"
        if not self.feed.ok:
            return "failed"
        # The agent can take another turn, so the screen offers the chat box.
        return "waiting" if self.resume and self.feed.session_id else "completed"

    def _collect_new(self) -> None:
        """Check and save the lines the agent added in this turn, each one once."""
        if not self.results.is_file():
            return
        lines = self.results.read_text(encoding="utf-8", errors="replace").split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        new = lines[self._lines_seen :]
        if not new:
            return
        self._lines_seen = len(lines)
        part = self.run_dir / f".results-{self._lines_seen}.jsonl"
        part.write_text("\n".join(new) + "\n", encoding="utf-8")
        try:
            outcome = self.collect(part, self.session)
        except MemoryUnavailableError as e:
            self._note(
                f"Memory is not available, so nothing was saved: {e}. {self.results} is kept."
            )
            return
        finally:
            part.unlink(missing_ok=True)
        for finding in outcome.findings:
            self._report(
                finding.title, finding.severity, f"{finding.endpoint}\n\n{finding.details}".strip()
            )
        for problem in outcome.rejected:
            self._note(f"Not saved: {problem}")

    def _report(self, title: str, severity: str, content: str) -> None:
        """A checked finding: in the run's report, and as a row in the chat like the built-in
        agent's reports."""
        self.tracer.add_vulnerability_report(title=title, content=content, severity=severity)
        args = {"title": title, "severity": severity, "content": content}
        execution = self.tracer.log_tool_execution_start(AGENT_ID, REPORT_TOOL, args)
        saved = "Saved to memory." if self.session else "Memory is off, so it was not saved."
        self.tracer.update_tool_execution(execution, "completed", {"output": saved})

    def _note(self, text: str) -> None:
        self.tracer.log_chat_message(
            content=f"Security Valley: {text}", role="assistant", agent_id=AGENT_ID
        )


def shows_in_ui(agent: str) -> bool:
    """Whether this agent can stream to the full-screen UI. Others open in their own window."""
    from securityvalley.interface.agent_events import stream_command
    from securityvalley.interface.own_agent import AgentError

    try:
        stream_command(agent, [])
    except AgentError:
        return False
    return True


def own_agent_run(args: Any, tracer: Tracer) -> OwnAgentRun:
    """The run for `securityvalley scan --agent`, wired to own_agent.py and agent_events.py."""
    from functools import partial

    from securityvalley.interface import own_agent
    from securityvalley.interface.agent_events import (
        resume_command,
        stream_agent,
        stream_command,
    )
    from securityvalley.interface.curl_guard import target_hosts
    from securityvalley.memory import get_memory_session

    session = get_memory_session()
    run_dir = Path("securityvalley_runs").absolute() / args.run_name
    if (run_dir / own_agent.RESULTS).exists():
        raise own_agent.AgentError(
            f"{run_dir / own_agent.RESULTS} already exists. Choose another --run-name."
        )
    sources = own_agent.code_dirs(args.targets_info)
    hosts = target_hosts(args.targets_info)
    command = stream_command(args.agent, sources, hosts=hosts)
    run_dir.mkdir(parents=True, exist_ok=True)

    def write_task(replayed: list[RetestResult]) -> None:
        task = own_agent.build_task(args.targets_info, session, args.instruction, replayed)
        (run_dir / "task.md").write_text(task, encoding="utf-8")

    return OwnAgentRun(
        tracer=tracer,
        command=command,
        run_dir=run_dir,
        stream=stream_agent,
        collect=own_agent.collect,
        session=session,
        env=own_agent.agent_env(),
        resume=partial(resume_command, args.agent, sources=sources, hosts=hosts),
        write_task=write_task,
        name=agent_name(args.agent),
        task="Security assessment of " + ", ".join(t["original"] for t in args.targets_info),
    )
