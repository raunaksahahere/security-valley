"""`securityvalley retest` and `securityvalley memory`: what a person can do with the memory."""

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from . import report
from .assets import asset_from_target
from .replay import RetestResult, retest
from .session import MemorySession
from .store import AssetMemory, MemoryUnavailableError


if TYPE_CHECKING:
    from .models import FindingStatus


STATUS_STYLE: dict[str, str] = {
    "open": "bold red",
    "regressed": "bold white on red",
    "fixed": "green",
    "accepted_risk": "yellow",
    "false_positive": "dim",
}


def add_memory_parsers(subparsers: Any) -> None:
    target = argparse.ArgumentParser(add_help=False)
    target.add_argument("-t", "--target", required=True, help="The asset whose memory to use.")

    parser = subparsers.add_parser(
        "retest",
        parents=[target],
        help="Replay every remembered proof against a web target, without an LLM",
    )
    parser.add_argument(
        "-H", "--header", action="append", default=[], help="Request header, such as a session."
    )
    parser.add_argument(
        "--allow-writes", action="store_true", help="Also replay requests that may change data."
    )

    memory = subparsers.add_parser("memory", help="See and control what is remembered")
    actions = memory.add_subparsers(dest="memory_command", required=True)

    def action(name: str, text: str) -> argparse.ArgumentParser:
        added: argparse.ArgumentParser = actions.add_parser(name, parents=[target], help=text)
        return added

    action("show", "List remembered findings, dead ends and decisions")
    action("history", "Show how one finding changed over time").add_argument("finding_id")
    action("brief", "Print exactly what the agent is told before a scan")
    action("ask", "Ask a question, answered only from memory").add_argument("text")
    action("decide", "Save a team decision for later assessments").add_argument("text")
    for name, text in (
        ("accept", "Mark a finding as accepted risk"),
        ("dismiss", "Mark a finding as a false positive"),
        ("reopen", "Mark a finding as open again"),
    ):
        sub = action(name, text)
        sub.add_argument("finding_id")
        sub.add_argument("--reason", required=True)
    correct = action("correct", "Correct a decision or a learned memory")
    correct.add_argument("id", help="The id that 'memory show' or 'memory ask' printed")
    correct.add_argument("text")
    action("export", "Print everything remembered as JSON")
    report_cmd = action("report", "Write an assessment report for a security analyst")
    report_cmd.add_argument(
        "-o", "--output", help="File to write: .pdf, .md or .json. Without it, Markdown is printed."
    )
    report_cmd.add_argument("--client", help="Who the report is for, shown on its cover")
    report_cmd.add_argument("--prepared-by", help="Who prepared the report")
    report_cmd.add_argument("--reviewed-by", help="Who reviewed the report")
    action("forget", "Erase everything remembered about an asset").add_argument(
        "--yes", action="store_true", help="Confirm. This cannot be undone."
    )


def _status(status: str) -> Text:
    return Text(status.replace("_", " "), style=STATUS_STYLE[status])


def print_recall(console: Console, memory: AssetMemory) -> None:
    findings, dead_ends = memory.findings(), memory.dead_ends()
    if not findings and not dead_ends:
        console.print(
            f"[cyan]Memory:[/] first assessment of {memory.asset.identity}.", highlight=False
        )
        return
    active = sum(f.status in ("open", "regressed") for f in findings)
    console.print(
        f"[cyan]Memory:[/] recalled {len(findings)} findings ({active} open) and "
        f"{len(dead_ends)} dead ends for {memory.asset.identity}.",
        highlight=False,
    )


def _show(console: Console, memory: AssetMemory) -> None:
    findings, dead_ends, decisions = memory.findings(), memory.dead_ends(), memory.decisions()
    console.print(Text(f"What is remembered about {memory.asset.identity}", style="bold"))
    if not (findings or dead_ends or decisions):
        console.print("Nothing yet. Run a scan to start.")
        return

    table = Table("ID", "Status", "Severity", "Finding", "Last checked")
    for finding in findings:
        table.add_row(
            finding.id,
            _status(finding.status),
            finding.severity,
            Text(finding.title),
            finding.history[-1].at[:10],
        )
    if findings:
        console.print(table)
    for d in dead_ends:
        reason = d.reason[:1].upper() + d.reason[1:]
        console.print(Text(f"Dead end: {d.area}: {d.attempted}. {reason}", style="dim"))
    for decision in decisions:
        console.print(Text(f"Decision {decision.id}: {decision.text}"))


def _print_retest(console: Console, results: list[RetestResult]) -> None:
    if not results:
        console.print("Nothing is remembered about this asset, so there is nothing to re-test.")
        return
    table = Table("Finding", "Before", "Now", "Evidence")
    for r in results:
        table.add_row(
            Text(f"{r.finding.id} {r.finding.title}"),
            _status(r.before),
            _status(r.after) if r.outcome in ("vulnerable", "not_reproduced") else r.outcome,
            Text(r.evidence),
        )
    console.print(table)


def _history(console: Console, memory: AssetMemory, finding_id: str) -> int:
    finding = memory.finding(finding_id)
    if finding is None:
        console.print(f"No remembered finding has the id {finding_id}.")
        return 1
    console.print(Text(finding.title, style="bold"))
    for event in finding.history:
        line = Text(f"  {event.at[:16].replace('T', ' ')}  ")
        console.print(line.append_text(_status(event.status)).append(f"  {event.note}"))
    return 0


def _parse_headers(values: list[str]) -> dict[str, str]:
    headers = {}
    for value in values:
        name, separator, content = value.partition(":")
        if not separator or not name.strip():
            raise ValueError("Headers look like 'Name: value'.")
        headers[name.strip()] = content.strip()
    return headers


def _change_status(console: Console, memory: AssetMemory, args: argparse.Namespace) -> int:
    statuses: dict[str, FindingStatus] = {
        "accept": "accepted_risk",
        "dismiss": "false_positive",
        "reopen": "open",
    }
    finding = memory.finding(args.finding_id)
    if finding is None:
        console.print(f"No remembered finding has the id {args.finding_id}.")
        return 1
    memory.set_status(finding, statuses[args.memory_command], args.reason)
    console.print(Text.assemble(f"{finding.title} is now ", _status(finding.status), "."))
    return 0


def _correct(console: Console, memory: AssetMemory, memory_id: str, text: str) -> int:
    if memory_id.isdecimal():
        memory.correct(int(memory_id), text)
    elif memory.correct_decision(memory_id, text) is None:
        console.print(f"Nothing remembered has the id {memory_id}.")
        return 1
    console.print("[green]Corrected.[/] The old version will not be used again.")
    return 0


def _report(console: Console, memory: AssetMemory, args: argparse.Namespace) -> int:
    engagement = {
        "client": args.client or "",
        "prepared_by": args.prepared_by or "",
        "reviewed_by": args.reviewed_by or "",
    }
    data = report.build(memory, engagement=engagement)
    output = args.output
    if output is None:
        print(report.to_markdown(data))  # noqa: T201
        return 0
    path = Path(output)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        path.write_bytes(report.to_pdf(data))
    elif suffix in (".md", ".markdown"):
        path.write_text(report.to_markdown(data), encoding="utf-8")
    elif suffix == ".json":
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        console.print("Give the report a .pdf, .md or .json name.")
        return 1
    console.print(Text.assemble("Wrote ", (str(path), "bold"), f": {data['summary']['posture']}"))
    return 0


def _run(console: Console, memory: AssetMemory, args: argparse.Namespace) -> int:  # noqa: PLR0911, PLR0912
    if args.command == "retest":
        results = retest(
            memory, headers=_parse_headers(args.header), allow_writes=args.allow_writes
        )
        _print_retest(console, results)
        return 2 if any(r.outcome == "vulnerable" for r in results) else 0

    name = args.memory_command
    if name == "show":
        _show(console, memory)
    elif name == "history":
        return _history(console, memory, args.finding_id)
    elif name == "brief":
        cue = f"Security assessment of {memory.asset.identity}"
        console.print(Text(MemorySession([memory]).prompt_block(cue)))
    elif name == "ask":
        result = memory.ask(args.text)
        console.print(Text(result["answer"]))
        for m in result["memories"]:
            console.print(Text(f"  {m['id']}  {m['text']}", style="dim"))
    elif name == "decide":
        decision = memory.decide(args.text)
        console.print(f"[green]Remembered[/] as {decision.id}.", highlight=False)
    elif name in ("accept", "dismiss", "reopen"):
        return _change_status(console, memory, args)
    elif name == "correct":
        return _correct(console, memory, args.id, args.text)
    elif name == "export":
        print(json.dumps(memory.export(), indent=2, ensure_ascii=False))  # noqa: T201
    elif name == "report":
        return _report(console, memory, args)
    elif name == "forget":
        if not args.yes:
            console.print(f"This erases everything about {memory.asset.identity}. Pass --yes.")
            return 1
        memory.forget()
        console.print(f"Forgot everything about {memory.asset.identity}.", highlight=False)
    return 0


def run_memory_command(args: argparse.Namespace) -> int:
    from securityvalley.interface.utils import infer_target_type

    console = Console()
    try:
        run = "retest" if args.command == "retest" else "console"
        memory = AssetMemory(asset_from_target(*infer_target_type(args.target)), run=run)
        return _run(console, memory, args)
    except (MemoryUnavailableError, ValueError) as e:
        console.print(Text(str(e), style="bold red"))
        return 1
