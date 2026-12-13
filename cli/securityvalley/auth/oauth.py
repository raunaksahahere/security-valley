"""Browser sign-in with Clerk, the same way a coding agent signs in to the MCP server.

1. Ask the Security Valley API where to sign in (RFC 9728), then ask Clerk how (RFC 8414).
2. Register this CLI with Clerk once (RFC 7591) and keep the client id.
3. Open the browser on Clerk's sign-in and consent page, with PKCE (RFC 7636), and catch the
   answer on a port on this computer only.
4. Trade the code for tokens meant for the API (RFC 8707), and refresh them when they expire.
"""

import base64
import hashlib
import http.server
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from typing import Any

import httpx

from .credentials import Credentials, get_credentials, save_credentials


DEFAULT_API_URL = "https://security-valley-showcase.onrender.com"
CALLBACK_HOST = "127.0.0.1"
CALLBACK_PORT = int(os.getenv("SECURITYVALLEY_CALLBACK_PORT", "54321"))
SCOPES = "openid profile email offline_access"
WAIT_SECONDS = 300


class AuthError(Exception):
    """Sign-in did not work. The message is safe to show."""


def api_url() -> str:
    return (os.getenv("SECURITYVALLEY_API_URL") or DEFAULT_API_URL).rstrip("/")


def _get(http: httpx.Client, url: str) -> dict[str, Any]:
    try:
        response = http.get(url)
        response.raise_for_status()
        return dict(response.json())
    except (httpx.HTTPError, ValueError) as e:
        raise AuthError(f"Could not read {url}. Is the server awake? Try again in a minute.") from e


def discover(http: httpx.Client, api: str) -> tuple[str, dict[str, Any]]:
    """The resource to ask a token for, and the sign-in server's endpoints."""
    resource = _get(http, f"{api}/.well-known/oauth-protected-resource/mcp")
    servers = resource.get("authorization_servers") or []
    if not servers:
        raise AuthError("This Security Valley server has no sign-in set up.")
    issuer = str(servers[0]).rstrip("/")
    metadata = _get(http, f"{issuer}/.well-known/oauth-authorization-server")
    metadata.setdefault("issuer", issuer)
    return str(resource["resource"]), metadata


def register(http: httpx.Client, metadata: dict[str, Any], redirect_uri: str) -> str:
    endpoint = metadata.get("registration_endpoint")
    if not endpoint:
        raise AuthError(
            "Clerk does not accept new clients yet. Turn on dynamic client registration under "
            "OAuth applications in the Clerk dashboard."
        )
    response = http.post(
        endpoint,
        json={
            "client_name": "Security Valley CLI",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": SCOPES,
        },
    )
    if response.status_code >= 400:
        raise AuthError(f"Clerk refused to register the CLI ({response.status_code}).")
    return str(response.json()["client_id"])


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class _Callback(http.server.BaseHTTPRequestHandler):
    result: dict[str, str]
    done: threading.Event

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path != "/callback":
            self.send_error(404)
            return
        type(self).result = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        ok = "code" in type(self).result
        page = (
            "Signed in to Security Valley. You can close this tab and go back to the terminal."
            if ok
            else "Sign-in did not finish. Go back to the terminal and try again."
        )
        body = (
            "<!doctype html><meta charset=utf-8><title>Security Valley</title>"
            "<body style='font:18px system-ui;background:#1c1c1d;color:#f2f2f2;"
            f"display:grid;place-items:center;height:100vh;margin:0'><p>{page}</p>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        type(self).done.set()

    def log_message(self, *_: Any) -> None:
        pass


def _wait_for_code(authorize_url: str, state: str, opener: Any = webbrowser.open) -> str:
    _Callback.result, _Callback.done = {}, threading.Event()
    try:
        server = http.server.HTTPServer((CALLBACK_HOST, CALLBACK_PORT), _Callback)
    except OSError as e:
        raise AuthError(f"Port {CALLBACK_PORT} on this computer is busy.") from e
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if not opener(authorize_url):
            print(f"Open this address to sign in:\n{authorize_url}")  # noqa: T201
        if not _Callback.done.wait(WAIT_SECONDS):
            raise AuthError("Sign-in took too long. Run `securityvalley login` again.")
    finally:
        server.shutdown()
        server.server_close()
    result = _Callback.result
    if result.get("state") != state:
        raise AuthError("The sign-in answer did not match this request. Try again.")
    if "code" not in result:
        raise AuthError(result.get("error_description") or result.get("error") or "Sign-in failed.")
    return result["code"]


def _tokens(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 400:
        raise AuthError(f"Clerk refused the sign-in ({response.status_code}). Try again.")
    tokens = dict(response.json())
    if "access_token" not in tokens:
        raise AuthError("Clerk sent no access token.")
    return tokens


def login(opener: Any = webbrowser.open) -> Credentials:
    api = api_url()
    redirect_uri = f"http://{CALLBACK_HOST}:{CALLBACK_PORT}/callback"
    with httpx.Client(timeout=30) as http:
        resource, metadata = discover(http, api)
        issuer = str(metadata["issuer"])
        earlier = get_credentials() or {}
        same = earlier.get("issuer") == issuer and earlier.get("client_id")
        client_id = str(earlier["client_id"]) if same else register(http, metadata, redirect_uri)

        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(24)
        query = urllib.parse.urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": SCOPES,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": resource,
            }
        )
        code = _wait_for_code(f"{metadata['authorization_endpoint']}?{query}", state, opener)
        tokens = _tokens(
            http.post(
                metadata["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": client_id,
                    "code_verifier": verifier,
                    "resource": resource,
                },
            )
        )
        credentials: Credentials = {
            "api_url": api,
            "issuer": issuer,
            "client_id": client_id,
            "resource": resource,
            **_token_fields(tokens),
        }
        credentials["email"] = _email(http, issuer, credentials["access_token"])
        return credentials


def _token_fields(tokens: dict[str, Any]) -> Credentials:
    fields: Credentials = {
        "access_token": str(tokens["access_token"]),
        "expires_at": int(time.time()) + int(tokens.get("expires_in", 3600)),
    }
    if tokens.get("refresh_token"):
        fields["refresh_token"] = str(tokens["refresh_token"])
    return fields


def _email(http: httpx.Client, issuer: str, token: str) -> str:
    try:
        headers = {"Authorization": f"Bearer {token}"}
        response = http.get(f"{issuer}/oauth/userinfo", headers=headers)
        return str(response.json().get("email") or "") if response.status_code == 200 else ""
    except (httpx.HTTPError, ValueError):
        return ""


def access_token() -> str:
    """A valid access token, refreshed first when it is about to run out."""
    credentials = get_credentials()
    if not credentials or not credentials.get("access_token"):
        raise AuthError("Sign in first: securityvalley login")
    if int(credentials.get("expires_at", 0)) > time.time() + 60:
        return credentials["access_token"]
    if not credentials.get("refresh_token"):
        raise AuthError("Your sign-in has ended. Run `securityvalley login` again.")
    with httpx.Client(timeout=30) as http:
        metadata = _get(http, f"{credentials['issuer']}/.well-known/oauth-authorization-server")
        tokens = _tokens(
            http.post(
                metadata["token_endpoint"],
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": credentials["refresh_token"],
                    "client_id": credentials["client_id"],
                    "resource": credentials.get("resource", ""),
                },
            )
        )
    credentials.update(_token_fields(tokens))
    save_credentials(credentials)
    return credentials["access_token"]
