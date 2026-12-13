"""`securityvalley login`, `logout`, `whoami` and `status`, and the sign-in other commands need."""

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from securityvalley.auth.credentials import clear_credentials, get_credentials, save_credentials
from securityvalley.auth.oauth import AuthError, access_token, login
from securityvalley.memory.assets import set_workspace
from securityvalley.memory.remote import RemoteGeniffy
from securityvalley.memory.store import set_client


console = Console()


def connect() -> dict[str, Any]:
    """Send memory calls to the Security Valley API as the signed-in person.

    Raises AuthError when nobody is signed in or the sign-in has ended.
    """
    credentials = get_credentials()
    if not credentials or not credentials.get("api_url"):
        raise AuthError("Sign in first: securityvalley login")
    access_token()  # refreshes now, so a run never stops halfway for an expired token
    client = RemoteGeniffy(credentials["api_url"], access_token)
    try:
        info = dict(client.request("whoami", {}))
    except Exception as e:
        raise AuthError(str(e) or "Security Valley could not be reached.") from e
    set_workspace(str(info["workspace"]))
    set_client(client)
    if credentials.get("workspace") != info["workspace"]:
        credentials["workspace"] = str(info["workspace"])
        save_credentials(credentials)
    return info


def require_sign_in() -> bool:
    """For every command but the sign-in ones: connect, or explain how to sign in."""
    try:
        connect()
    except AuthError as e:
        console.print(f"[red]{e}[/]")
        console.print("[dim]Security Valley is for signed-in users. Sign up on the website.[/]")
        return False
    return True


def cmd_login() -> int:
    console.print("[bold]Signing in to Security Valley.[/] Your browser opens the sign-in page.")
    console.print("[dim]Use your email and password, approve the CLI, then come back here.[/]")
    try:
        credentials = login()
    except AuthError as e:
        console.print(f"[red]{e}[/]")
        return 1
    save_credentials(credentials)
    try:
        info = connect()
    except AuthError as e:
        console.print(f"[red]Signed in, but the API refused the token: {e}[/]")
        return 1
    who = credentials.get("email") or "your account"
    console.print(
        Panel(
            f"Signed in as [bold]{who}[/].\n{info.get('assets', 0)} assets in your memory.",
            title="Security Valley",
            border_style="green",
        )
    )
    return 0


def cmd_logout() -> int:
    if not get_credentials():
        console.print("[yellow]Not signed in.[/]")
        return 0
    clear_credentials()
    console.print("[green]Signed out.[/] The tokens on this computer were deleted.")
    return 0


def cmd_whoami() -> int:
    credentials = get_credentials()
    if not credentials:
        console.print("[yellow]Not signed in.[/] Run `securityvalley login`.")
        return 1
    console.print(credentials.get("email") or "Signed in (no email shared)")
    return 0


def cmd_status() -> int:
    credentials = get_credentials()
    if not credentials:
        console.print("[yellow]Not signed in.[/] Run `securityvalley login`.")
        return 1
    try:
        info = connect()
    except AuthError as e:
        console.print(f"[red]{e}[/]")
        return 1
    table = Table(show_header=False, box=None)
    table.add_row("Account", credentials.get("email") or "-")
    table.add_row("API", credentials.get("api_url", "-"))
    table.add_row("Assets", str(info.get("assets", 0)))
    table.add_row("Website", "Your assets and history are on the website's dashboard.")
    console.print(table)
    return 0
