"""Run a coding agent without its own window and turn what it does into a few plain events.

Every event is a dict with a "kind":
  session      id                              resume it later with resume_command()
  message      text
  tool_start   id, tool, args
  tool_end     id, ok, output
  finding      title, severity, endpoint, details      written by the agent, not verified yet
  usage        input_tokens, output_tokens, cached_tokens, cost      cost is None if unknown
  done         ok, error                       always the last one
"""

import json
import os
import shlex
import shutil
import signal
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .curl_guard import hook_settings
from .own_agent import PROMPT, RESULTS, AgentError


Event = dict[str, Any]

_MAX_OUTPUT = 4000
_LOG = "agent.log"
# Claude names its tools differently. These are the names the screen knows how to draw.
_CLAUDE_TOOLS = {
    "Bash": "terminal_execute",
    "Edit": "file_edit_action",
    "Write": "file_edit_action",
    "WebSearch": "web_search_action",
}


def stream_command(
    agent: str,
    sources: list[str] | None = None,
    model: str | None = None,
    *,
    hosts: list[str] | None = None,
) -> list[str]:
    """The command that makes an agent work unattended and report each step as JSON.

    `hosts` are the targets' host names, the only ones Claude Code's curl may reach.
    """
    return _command(agent, PROMPT, sources, model, hosts=hosts)


def resume_command(
    agent: str,
    session_id: str,
    message: str,
    sources: list[str] | None = None,
    model: str | None = None,
    *,
    hosts: list[str] | None = None,
) -> list[str]:
    """Send a follow-up to a session that a "session" event named."""
    return _command(agent, message, sources, model, session_id, hosts=hosts)


def _command(
    agent: str,
    prompt: str,
    sources: list[str] | None,
    model: str | None,
    resume: str | None = None,
    *,
    hosts: list[str] | None = None,
) -> list[str]:
    model = model or os.getenv("SECURITYVALLEY_AGENT_MODEL")
    if agent == "claude":
        # Anthropic does not let a product route requests through a user's Claude plan, so this
        # needs an API key. The second variable is for our own tests on our own account.
        if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("SECURITYVALLEY_DEV_CLAUDE_PLAN")):
            raise AgentError(
                "Claude Code in the full screen needs ANTHROPIC_API_KEY. Without one, it can "
                "still run in its own window."
            )
        command = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose"]
        # Only our task: no hooks, plugins or servers from the person's own setup.
        command += ["--strict-mcp-config", "--setting-sources", ""]
        # File edits stay in the run directory, and curl is the only shell command.
        command += ["--permission-mode", "acceptEdits", "--tools", "Bash,Read,Write,Edit,Glob,Grep"]
        command += ["--allowedTools", "Bash(curl *)"]
        # curl alone can still read, write and send local files, so a hook checks each command.
        command += ["--settings", json.dumps(hook_settings(hosts))]
        command += ["--model", model] if model else []
        command += ["--resume", resume] if resume else []
        command += ["--add-dir", *sources] if sources else []
    elif agent == "codex":
        command = ["codex", "exec", *(["resume"] if resume else [])]
        command += ["--json", "--skip-git-repo-check", "-c", 'sandbox_mode="workspace-write"']
        command += ["-c", "sandbox_workspace_write.network_access=true"]
        command += ["-m", model] if model else []
        command += [*([resume] if resume else []), prompt]
    else:
        raise AgentError("The full screen works with --agent claude or codex.")

    program = shutil.which(command[0])
    if program is None:
        raise AgentError(f"'{command[0]}' was not found. Install it and sign in first.")
    return [program, *command[1:]]


def _text(content: Any) -> str:
    """Claude gives a tool's output as a string or as a list of blocks."""
    if isinstance(content, list):
        content = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content or "")[:_MAX_OUTPUT]


def claude_events(line: dict[str, Any]) -> Iterator[Event]:
    kind = line.get("type")
    if kind == "system" and line.get("subtype") == "init":
        yield {"kind": "session", "id": line["session_id"]}
    elif kind == "assistant":
        for block in line["message"]["content"]:
            if block["type"] == "text" and block["text"].strip():
                yield {"kind": "message", "text": block["text"]}
            elif block["type"] == "tool_use":
                tool = _CLAUDE_TOOLS.get(block["name"], block["name"])
                yield {
                    "kind": "tool_start",
                    "id": block["id"],
                    "tool": tool,
                    "args": block["input"],
                }
    elif kind == "user" and isinstance(line["message"]["content"], list):
        for block in line["message"]["content"]:
            if block["type"] == "tool_result":
                yield {
                    "kind": "tool_end",
                    "id": block["tool_use_id"],
                    "ok": not block.get("is_error"),
                    "output": _text(block.get("content")),
                }
    elif kind == "result":
        used = line.get("usage") or {}
        cached = used.get("cache_read_input_tokens", 0)
        yield {
            "kind": "usage",
            "input_tokens": used.get("input_tokens", 0)
            + used.get("cache_creation_input_tokens", 0)
            + cached,
            "output_tokens": used.get("output_tokens", 0),
            "cached_tokens": cached,
            "cost": line.get("total_cost_usd"),
        }
        failed = bool(line.get("is_error"))
        error = str(line.get("result") or line.get("subtype")) if failed else None
        yield {"kind": "done", "ok": not failed, "error": error}


def _plain_command(command: str) -> str:
    """Codex reports `/bin/bash -lc 'curl ...'`. Show only what it ran."""
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    return words[2] if len(words) == 3 and words[1] in ("-c", "-lc") else command


def codex_events(line: dict[str, Any]) -> Iterator[Event]:
    kind = line.get("type")
    item = line.get("item") or {}
    if kind == "thread.started":
        yield {"kind": "session", "id": line["thread_id"]}
    elif item.get("type") == "agent_message" and kind == "item.completed":
        yield {"kind": "message", "text": item["text"]}
    elif item.get("type") == "command_execution" and kind == "item.started":
        args = {"command": _plain_command(item["command"])}
        yield {"kind": "tool_start", "id": item["id"], "tool": "terminal_execute", "args": args}
    elif item.get("type") == "command_execution" and kind == "item.completed":
        yield {
            "kind": "tool_end",
            "id": item["id"],
            "ok": item.get("exit_code") == 0,
            "output": _text(item.get("aggregated_output")),
        }
    elif kind == "turn.completed":
        used = line.get("usage") or {}
        yield {
            "kind": "usage",
            "input_tokens": used.get("input_tokens", 0),
            "output_tokens": used.get("output_tokens", 0),
            "cached_tokens": used.get("cached_input_tokens", 0),
            "cost": None,
        }
        yield {"kind": "done", "ok": True, "error": None}
    elif kind == "turn.failed":
        yield {"kind": "done", "ok": False, "error": str((line.get("error") or {}).get("message"))}


class _NewFindings:
    """Reads the results file again after each step, since an agent may append or rewrite it."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._seen = set(self._lines())

    def _lines(self) -> list[str]:
        if not self._path.is_file():
            return []
        # Whatever follows the last newline may be half written.
        return self._path.read_text(encoding="utf-8", errors="replace").split("\n")

    def read(self, *, final: bool = False) -> Iterator[Event]:
        lines = self._lines()
        for raw in lines if final else lines[:-1]:
            if not raw.strip() or raw in self._seen:
                continue
            self._seen.add(raw)
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("type") == "finding":
                fields = ("title", "severity", "endpoint", "details")
                yield {"kind": "finding", **{name: str(data.get(name) or "") for name in fields}}


def stop_agent(process: "subprocess.Popen[str]") -> None:
    """Stop the agent and everything it started. The stream then ends with a done event."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
            process.wait(timeout=5)
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue
        else:
            return


def stream_agent(
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    on_start: "Callable[[subprocess.Popen[str]], None] | None" = None,
) -> Iterator[Event]:
    """Run the agent and yield events as they happen.

    `on_start` gets the process, so another thread can pass it to stop_agent().
    """
    parse: Callable[[dict[str, Any]], Iterator[Event]] = (
        codex_events if Path(command[0]).stem == "codex" else claude_events
    )
    findings = _NewFindings(cwd / RESULTS)
    done: Event | None = None
    broken: str | None = None

    with (cwd / _LOG).open("a", encoding="utf-8") as log:
        try:
            process = subprocess.Popen(  # noqa: S603
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            )
        except OSError as e:
            yield {"kind": "done", "ok": False, "error": f"The agent did not start: {e}"}
            return

        try:
            if on_start:
                on_start(process)
            assert process.stdout is not None
            for raw in process.stdout:
                try:
                    line = json.loads(raw)
                    events = list(parse(line)) if isinstance(line, dict) else []
                except (ValueError, KeyError, TypeError, AttributeError):
                    # A new agent version may change a line. Keep it and carry on.
                    log.write(raw)
                    broken = broken or "Some of the agent's output was not understood"
                    continue
                yield from findings.read()
                for event in events:
                    if event["kind"] == "done":
                        done = event
                    else:
                        yield event
            code = process.wait()
            yield from findings.read(final=True)
        finally:
            if process.poll() is None:
                stop_agent(process)

    if code < 0:
        done = {"kind": "done", "ok": False, "error": "Stopped"}
    elif done is None:
        reason = broken or f"The agent exited with {code} before finishing"
        done = {"kind": "done", "ok": False, "error": f"{reason}. See {cwd / _LOG}."}
    yield done
