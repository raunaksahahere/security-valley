#!/usr/bin/env python3
"""
Security Valley Agent Interface

CLI entry point supporting:
- securityvalley login
- securityvalley logout
- securityvalley whoami
- securityvalley status
- securityvalley scan --target <target> [options]
"""

import argparse
import asyncio
import logging
import os
import shutil
import sys
from pathlib import Path

import litellm
from docker.errors import DockerException
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from securityvalley.interface.agent_bridge import shows_in_ui
from securityvalley.interface.cli import run_cli
from securityvalley.interface.own_agent import NETWORK_ENV, scan_with_own_agent
from securityvalley.interface.tui import run_tui
from securityvalley.interface.utils import (
    assign_workspace_subdirs,
    build_llm_stats_text,
    build_stats_text,
    check_docker_connection,
    clone_repository,
    collect_local_sources,
    generate_run_name,
    image_exists,
    infer_target_type,
    process_pull_line,
    validate_llm_response,
)
from securityvalley.memory import (
    MemoryUnavailableError,
    get_memory_session,
    open_memory_session,
    set_memory_session,
)
from securityvalley.memory.commands import add_memory_parsers, print_recall, run_memory_command
from securityvalley.runtime.docker_runtime import SECURITYVALLEY_IMAGE
from securityvalley.telemetry.tracer import get_global_tracer


logging.getLogger().setLevel(logging.ERROR)


def validate_environment() -> None:  # noqa: PLR0912, PLR0915
    console = Console()
    missing_required_vars = []
    missing_optional_vars = []

    if not os.getenv("SECURITYVALLEY_LLM"):
        missing_required_vars.append("SECURITYVALLEY_LLM")

    has_base_url = any(
        [
            os.getenv("LLM_API_BASE"),
            os.getenv("OPENAI_API_BASE"),
            os.getenv("LITELLM_BASE_URL"),
            os.getenv("OLLAMA_API_BASE"),
        ]
    )

    if not os.getenv("LLM_API_KEY"):
        if not has_base_url:
            missing_required_vars.append("LLM_API_KEY")
        else:
            missing_optional_vars.append("LLM_API_KEY")

    if not has_base_url:
        missing_optional_vars.append("LLM_API_BASE")

    if not os.getenv("PERPLEXITY_API_KEY"):
        missing_optional_vars.append("PERPLEXITY_API_KEY")

    if missing_required_vars:
        error_text = Text()
        error_text.append("❌ ", style="bold red")
        error_text.append("MISSING REQUIRED ENVIRONMENT VARIABLES", style="bold red")
        error_text.append("\n\n", style="white")

        for var in missing_required_vars:
            error_text.append(f"• {var}", style="bold yellow")
            error_text.append(" is not set\n", style="white")

        if missing_optional_vars:
            error_text.append("\nOptional environment variables:\n", style="dim white")
            for var in missing_optional_vars:
                error_text.append(f"• {var}", style="dim yellow")
                error_text.append(" is not set\n", style="dim white")

        error_text.append("\nRequired environment variables:\n", style="white")
        for var in missing_required_vars:
            if var == "SECURITYVALLEY_LLM":
                error_text.append("• ", style="white")
                error_text.append("SECURITYVALLEY_LLM", style="bold cyan")
                error_text.append(
                    " - Model name to use with litellm (e.g., 'openai/gpt-5')\n",
                    style="white",
                )
            elif var == "LLM_API_KEY":
                error_text.append("• ", style="white")
                error_text.append("LLM_API_KEY", style="bold cyan")
                error_text.append(
                    " - API key for the LLM provider (required for cloud providers)\n",
                    style="white",
                )

        if missing_optional_vars:
            error_text.append("\nOptional environment variables:\n", style="white")
            for var in missing_optional_vars:
                if var == "LLM_API_KEY":
                    error_text.append("• ", style="white")
                    error_text.append("LLM_API_KEY", style="bold cyan")
                    error_text.append(" - API key for the LLM provider\n", style="white")
                elif var == "LLM_API_BASE":
                    error_text.append("• ", style="white")
                    error_text.append("LLM_API_BASE", style="bold cyan")
                    error_text.append(
                        " - Custom API base URL if using local models (e.g., Ollama, LMStudio)\n",
                        style="white",
                    )
                elif var == "PERPLEXITY_API_KEY":
                    error_text.append("• ", style="white")
                    error_text.append("PERPLEXITY_API_KEY", style="bold cyan")
                    error_text.append(
                        " - API key for Perplexity AI web search (enables real-time research)\n",
                        style="white",
                    )

        error_text.append("\nExample setup:\n", style="white")
        error_text.append("export SECURITYVALLEY_LLM='openai/gpt-5'\n", style="dim white")

        if "LLM_API_KEY" in missing_required_vars:
            error_text.append("export LLM_API_KEY='your-api-key-here'\n", style="dim white")

        if missing_optional_vars:
            for var in missing_optional_vars:
                if var == "LLM_API_KEY":
                    error_text.append(
                        "export LLM_API_KEY='your-api-key-here'  # optional with local models\n",
                        style="dim white",
                    )
                elif var == "LLM_API_BASE":
                    error_text.append(
                        "export LLM_API_BASE='http://localhost:11434'  "
                        "# needed for local models only\n",
                        style="dim white",
                    )
                elif var == "PERPLEXITY_API_KEY":
                    error_text.append(
                        "export PERPLEXITY_API_KEY='your-perplexity-key-here'\n", style="dim white"
                    )

        panel = Panel(
            error_text,
            title="[bold red]🛡️  SECURITY VALLEY CONFIGURATION ERROR",
            title_align="center",
            border_style="red",
            padding=(1, 2),
        )

        console.print("\n")
        console.print(panel)
        console.print()
        sys.exit(1)


def check_docker_installed() -> None:
    if shutil.which("docker") is None:
        console = Console()
        error_text = Text()
        error_text.append("❌ ", style="bold red")
        error_text.append("DOCKER NOT INSTALLED", style="bold red")
        error_text.append("\n\n", style="white")
        error_text.append("The 'docker' CLI was not found in your PATH.\n", style="white")
        error_text.append(
            "Please install Docker and ensure the 'docker' command is available.\n\n", style="white"
        )

        panel = Panel(
            error_text,
            title="[bold red]🛡️  SECURITY VALLEY STARTUP ERROR",
            title_align="center",
            border_style="red",
            padding=(1, 2),
        )
        console.print("\n", panel, "\n")
        sys.exit(1)


async def warm_up_llm() -> None:
    console = Console()

    try:
        model_name = os.getenv("SECURITYVALLEY_LLM", "openai/gpt-5")
        api_key = os.getenv("LLM_API_KEY")

        if api_key:
            litellm.api_key = api_key

        api_base = (
            os.getenv("LLM_API_BASE")
            or os.getenv("OPENAI_API_BASE")
            or os.getenv("LITELLM_BASE_URL")
            or os.getenv("OLLAMA_API_BASE")
        )
        if api_base:
            litellm.api_base = api_base

        test_messages = [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Reply with just 'OK'."},
        ]

        llm_timeout = int(os.getenv("LLM_TIMEOUT", "600"))

        response = litellm.completion(
            model=model_name,
            messages=test_messages,
            timeout=llm_timeout,
        )

        validate_llm_response(response)

    except Exception as e:  # noqa: BLE001
        error_text = Text()
        error_text.append("❌ ", style="bold red")
        error_text.append("LLM CONNECTION FAILED", style="bold red")
        error_text.append("\n\n", style="white")
        error_text.append("Could not establish connection to the language model.\n", style="white")
        error_text.append("Please check your configuration and try again.\n", style="white")
        error_text.append(f"\nError: {e}", style="dim white")

        panel = Panel(
            error_text,
            title="[bold red]🛡️  SECURITY VALLEY STARTUP ERROR",
            title_align="center",
            border_style="red",
            padding=(1, 2),
        )

        console.print("\n")
        console.print(panel)
        console.print()
        sys.exit(1)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Security Valley - AI-Powered Penetration Testing CLI\nby TheVirtualValley | https://thevirtualvalley.com",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Login command
    subparsers.add_parser(
        "login",
        help="Sign in with your Security Valley account (opens the browser)",
    )

    # Logout command
    subparsers.add_parser("logout", help="Sign out and delete the tokens on this computer")

    # Whoami command
    subparsers.add_parser("whoami", help="Show who is signed in")

    # Status command
    subparsers.add_parser("status", help="Check the sign-in and show your assets")

    # Scan command (existing functionality)
    scan_parser = subparsers.add_parser(
        "scan",
        help="Run a penetration test",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Web application penetration test
  securityvalley scan --target https://example.com

  # GitHub repository analysis
  securityvalley scan --target https://github.com/user/repo

  # Local code analysis
  securityvalley scan --target ./my-project

  # Multiple targets
  securityvalley scan --target https://github.com/user/repo --target https://example.com

  # Custom instructions
  securityvalley scan --target example.com --instruction "Focus on authentication vulnerabilities"
        """,
    )
    scan_parser.add_argument(
        "-t",
        "--target",
        type=str,
        required=True,
        action="append",
        help="Target to test (URL, repository, local directory path, domain name, or IP address). "
        "Can be specified multiple times for multi-target scans.",
    )
    scan_parser.add_argument(
        "--instruction",
        type=str,
        help="Custom instructions for the penetration test.",
    )
    scan_parser.add_argument(
        "--run-name",
        type=str,
        help="Custom name for this penetration test run",
    )
    scan_parser.add_argument(
        "-n",
        "--non-interactive",
        action="store_true",
        help="Run in non-interactive mode (no TUI, exits on completion).",
    )
    scan_parser.add_argument(
        "--no-memory",
        action="store_true",
        help="Start from zero: neither read nor write asset memory. For comparing runs.",
    )

    scan_parser.add_argument(
        "--agent",
        default=os.getenv("SECURITYVALLEY_AGENT") or None,
        help="Let your own coding agent do the testing: 'claude', 'codex', or any command with "
        "{prompt} in it. Needs no LLM key and no Docker. Default: SECURITYVALLEY_AGENT.",
    )

    scan_parser.add_argument(
        "--agent-network",
        action="store_true",
        help="Let a Codex agent use the network, which it needs to reach a URL target. It runs "
        "on this computer, so it can then also reach any other host. Off by default.",
    )

    add_memory_parsers(subparsers)

    # For backward compatibility, also allow the old syntax without subcommand
    parser.add_argument(
        "-t",
        "--target",
        type=str,
        action="append",
        help=argparse.SUPPRESS,  # Hidden, for backward compatibility
    )
    parser.add_argument(
        "--instruction",
        type=str,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--run-name",
        type=str,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "-n",
        "--non-interactive",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    args = parser.parse_args()

    # Handle backward compatibility: if --target is used without subcommand
    if args.command is None and args.target:
        args.command = "scan"

    # If no command and no target, show help
    if args.command is None:
        parser.print_help()
        sys.exit(0)

    # Process scan command arguments
    if args.command == "scan":
        if not args.target:
            scan_parser.error("the following arguments are required: -t/--target")

        if args.instruction:
            instruction_path = Path(args.instruction)
            if instruction_path.exists() and instruction_path.is_file():
                try:
                    with instruction_path.open(encoding="utf-8") as f:
                        args.instruction = f.read().strip()
                        if not args.instruction:
                            scan_parser.error(f"Instruction file '{instruction_path}' is empty")
                except Exception as e:  # noqa: BLE001
                    scan_parser.error(f"Failed to read instruction file '{instruction_path}': {e}")

        args.targets_info = []
        for target in args.target:
            try:
                target_type, target_dict = infer_target_type(target)

                if target_type == "local_code":
                    display_target = target_dict.get("target_path", target)
                else:
                    display_target = target

                args.targets_info.append(
                    {"type": target_type, "details": target_dict, "original": display_target}
                )
            except ValueError:
                scan_parser.error(f"Invalid target '{target}'")

        assign_workspace_subdirs(args.targets_info)

    return args


def display_completion_message(args: argparse.Namespace, results_path: Path) -> None:
    console = Console()
    tracer = get_global_tracer()

    scan_completed = False
    if tracer and tracer.scan_results:
        scan_completed = tracer.scan_results.get("scan_completed", False)

    has_vulnerabilities = tracer and len(tracer.vulnerability_reports) > 0

    completion_text = Text()
    if scan_completed:
        completion_text.append("🦉 ", style="bold white")
        completion_text.append("AGENT FINISHED", style="bold green")
        completion_text.append(" • ", style="dim white")
        completion_text.append("Penetration test completed", style="white")
    else:
        completion_text.append("🦉 ", style="bold white")
        completion_text.append("SESSION ENDED", style="bold yellow")
        completion_text.append(" • ", style="dim white")
        completion_text.append("Penetration test interrupted by user", style="white")

    stats_text = build_stats_text(tracer)
    llm_stats_text = build_llm_stats_text(tracer)

    target_text = Text()
    if len(args.targets_info) == 1:
        target_text.append("🎯 Target: ", style="bold cyan")
        target_text.append(args.targets_info[0]["original"], style="bold white")
    else:
        target_text.append("🎯 Targets: ", style="bold cyan")
        target_text.append(f"{len(args.targets_info)} targets\n", style="bold white")
        for i, target_info in enumerate(args.targets_info):
            target_text.append("   • ", style="dim white")
            target_text.append(target_info["original"], style="white")
            if i < len(args.targets_info) - 1:
                target_text.append("\n")

    panel_parts = [completion_text, "\n\n", target_text]

    if stats_text.plain:
        panel_parts.extend(["\n", stats_text])

    if llm_stats_text.plain:
        panel_parts.extend(["\n", llm_stats_text])

    if scan_completed or has_vulnerabilities:
        results_text = Text()
        results_text.append("📊 Results Saved To: ", style="bold cyan")
        results_text.append(str(results_path), style="bold yellow")
        panel_parts.extend(["\n\n", results_text])

    panel_content = Text.assemble(*panel_parts)

    border_style = "green" if scan_completed else "yellow"

    panel = Panel(
        panel_content,
        title="[bold green]🛡️  SECURITY VALLEY CYBERSECURITY AGENT",
        title_align="center",
        border_style=border_style,
        padding=(1, 2),
    )

    console.print("\n")
    console.print(panel)
    console.print()


def pull_docker_image() -> None:
    console = Console()
    client = check_docker_connection()

    if image_exists(client, SECURITYVALLEY_IMAGE):
        return

    console.print()
    console.print(f"[bold cyan]🐳 Pulling Docker image:[/] {SECURITYVALLEY_IMAGE}")
    console.print("[dim yellow]This only happens on first run and may take a few minutes...[/]")
    console.print()

    with console.status("[bold cyan]Downloading image layers...", spinner="dots") as status:
        try:
            layers_info: dict[str, str] = {}
            last_update = ""

            for line in client.api.pull(SECURITYVALLEY_IMAGE, stream=True, decode=True):
                last_update = process_pull_line(line, layers_info, status, last_update)

        except DockerException as e:
            console.print()
            error_text = Text()
            error_text.append("❌ ", style="bold red")
            error_text.append("FAILED TO PULL IMAGE", style="bold red")
            error_text.append("\n\n", style="white")
            error_text.append(f"Could not download: {SECURITYVALLEY_IMAGE}\n", style="white")
            error_text.append(str(e), style="dim red")

            panel = Panel(
                error_text,
                title="[bold red]🛡️  DOCKER PULL ERROR",
                title_align="center",
                border_style="red",
                padding=(1, 2),
            )
            console.print(panel, "\n")
            sys.exit(1)

    success_text = Text()
    success_text.append("✅ ", style="bold green")
    success_text.append("Successfully pulled Docker image", style="green")
    console.print(success_text)
    console.print()


def open_scan_memory(args: argparse.Namespace) -> None:
    """Recall the assets before any work starts, so a broken setup fails here and not mid-scan."""
    console = Console()
    if getattr(args, "no_memory", False):
        console.print("[yellow]Asset memory is off. This scan starts from zero.[/]")
        return
    try:
        session = open_memory_session(args.targets_info, run=args.run_name)
        for memory in session.memories:
            print_recall(console, memory)
    except MemoryUnavailableError as e:
        console.print(f"[bold red]Asset memory is not available:[/] {e}", highlight=False)
        console.print("Fix it, or pass --no-memory to start from zero.")
        sys.exit(1)
    set_memory_session(session)


def run_scan(args: argparse.Namespace) -> None:
    """Run the scan command (original main functionality)."""
    if not args.run_name:
        args.run_name = generate_run_name(args.targets_info)
    open_scan_memory(args)

    agent = getattr(args, "agent", None)
    if getattr(args, "agent_network", False):
        os.environ[NETWORK_ENV] = "1"
    elif agent == "codex" and any(
        t["type"] in ("web_application", "ip_address") for t in args.targets_info
    ):
        Console().print(
            "[yellow]Codex runs without network, so it cannot reach a URL or IP target. "
            "Add --agent-network to allow it (it can then reach any host).[/]"
        )
    if not agent:
        check_docker_installed()
        pull_docker_image()

        validate_environment()
        asyncio.run(warm_up_llm())

    for target_info in args.targets_info:
        if target_info["type"] == "repository":
            repo_url = target_info["details"]["target_repo"]
            dest_name = target_info["details"].get("workspace_subdir")
            cloned_path = clone_repository(repo_url, args.run_name, dest_name)
            target_info["details"]["cloned_repo_path"] = cloned_path

    # The full-screen UI shows agents that stream JSON. Others open in their own window.
    if agent and (args.non_interactive or not shows_in_ui(agent)):
        sys.exit(
            scan_with_own_agent(
                agent,
                args.targets_info,
                args.run_name,
                get_memory_session(),
                instruction=args.instruction,
                non_interactive=args.non_interactive,
            )
        )

    args.local_sources = collect_local_sources(args.targets_info)

    if args.non_interactive:
        asyncio.run(run_cli(args))
    else:
        asyncio.run(run_tui(args))

    results_path = Path("securityvalley_runs") / args.run_name
    display_completion_message(args, results_path)

    if args.non_interactive:
        tracer = get_global_tracer()
        if tracer and tracer.vulnerability_reports:
            sys.exit(2)


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    args = parse_arguments()

    # Handle auth commands
    if args.command == "login":
        from securityvalley.auth.commands import cmd_login

        sys.exit(cmd_login())

    elif args.command == "logout":
        from securityvalley.auth.commands import cmd_logout

        sys.exit(cmd_logout())

    elif args.command == "whoami":
        from securityvalley.auth.commands import cmd_whoami

        sys.exit(cmd_whoami())

    elif args.command == "status":
        from securityvalley.auth.commands import cmd_status

        sys.exit(cmd_status())

    elif args.command in ("memory", "retest", "scan"):
        # Everything else is for signed-in users, and reaches memory through the API.
        from securityvalley.auth.commands import require_sign_in

        if not require_sign_in():
            sys.exit(1)
        if args.command == "scan":
            run_scan(args)
        else:
            sys.exit(run_memory_command(args))


if __name__ == "__main__":
    main()
