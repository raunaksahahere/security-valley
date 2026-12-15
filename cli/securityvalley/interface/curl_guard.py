"""Let a coding agent send plain curl requests to the targets, and nothing else.

Claude Code in the full screen may only run `curl`, but curl alone can read and write local
files, upload them, load a library and reach any host. A page under test can tell the agent to
do any of that, so this check runs as a Claude Code PreToolUse hook. The hook sees the command
before a shell expands it, which is the only place $(...) and chaining can still be refused.

`check()` returns why a command is refused, or None when it may run.
"""

import json
import shlex
import sys
from typing import Any
from urllib.parse import urlsplit


# Options that write or read local files, load code, or send the request somewhere else.
_REFUSED = {
    "-o": "writes a local file",
    "--output": "writes a local file",
    "--output-dir": "writes a local file",
    "--create-dirs": "writes a local file",
    "-O": "writes a local file",
    "--remote-name": "writes a local file",
    "--remote-name-all": "writes a local file",
    "-J": "writes a local file",
    "--remote-header-name": "writes a local file",
    "-D": "writes a local file",
    "--dump-header": "writes a local file",
    "-c": "writes a local file",
    "--cookie-jar": "writes a local file",
    "--trace": "writes a local file",
    "--trace-ascii": "writes a local file",
    "--stderr": "writes a local file",
    "--libcurl": "writes a local file",
    "--etag-save": "writes a local file",
    "--etag-compare": "reads a local file",
    "--hsts": "writes a local file",
    "--alt-svc": "writes a local file",
    "--ssl-sessions": "writes a local file",
    "-T": "uploads a local file",
    "--upload-file": "uploads a local file",
    "-K": "reads more options from a file",
    "--config": "reads more options from a file",
    "-n": "reads saved passwords",
    "--netrc": "reads saved passwords",
    "--netrc-optional": "reads saved passwords",
    "--netrc-file": "reads saved passwords",
    "--engine": "loads a library",
    "--variable": "reads local files or environment variables",
    "--expand-url": "uses variables",
    "--expand-data": "uses variables",
    "-x": "sends the request through another host",
    "--proxy": "sends the request through another host",
    "--preproxy": "sends the request through another host",
    "--socks4": "sends the request through another host",
    "--socks4a": "sends the request through another host",
    "--socks5": "sends the request through another host",
    "--socks5-hostname": "sends the request through another host",
    "--connect-to": "sends the request to another host",
    "--resolve": "sends the request to another host",
    "--doh-url": "asks another host to resolve names",
    "--dns-servers": "asks another host to resolve names",
    "--unix-socket": "connects to a local socket",
    "--abstract-unix-socket": "connects to a local socket",
    "--proto": "changes which protocols are allowed",
    "--proto-redir": "changes which protocols are allowed",
    "--proto-default": "changes which protocols are allowed",
}

# Short options that take a value: in `-sLo out` the o takes "out".
_SHORT_WITH_VALUE = set("AbcCdDeEFHKmoPQrtTuUwxXyYz")
# Long options that take a value, so it is not read as a URL.
_LONG_WITH_VALUE = {
    "--data",
    "--data-ascii",
    "--data-binary",
    "--data-raw",
    "--data-urlencode",
    "--json",
    "--url",
    "--form",
    "--form-string",
    "--header",
    "--proxy-header",
    "--cookie",
    "--user-agent",
    "--referer",
    "--request",
    "--user",
    "--max-time",
    "--connect-timeout",
    "--retry",
    "--write-out",
    "--range",
    "--url-query",
    "--max-redirs",
    "--limit-rate",
    "--oauth2-bearer",
    "--aws-sigv4",
    "--cert",
    "--key",
    "--cacert",
    "--capath",
    "--crlfile",
    "--pinnedpubkey",
    "--cert-type",
    "--key-type",
    "--pass",
    "--ciphers",
    "--tls-max",
    "--interface",
    "--local-port",
    "--keepalive-time",
    "--expect100-timeout",
    "--retry-delay",
    "--retry-max-time",
    "--continue-at",
    "--time-cond",
    "--quote",
    "--telnet-option",
    "--mail-from",
    "--mail-rcpt",
    "--max-filesize",
    "--speed-limit",
    "--speed-time",
} | set(_REFUSED)
_SHORT_NAMES = {
    "A": "--user-agent", "b": "--cookie", "d": "--data", "e": "--referer", "F": "--form",
    "H": "--header", "u": "--user", "w": "--write-out", "X": "--request",
}  # fmt: skip
_SCHEMES = {"http", "https"}


def _shell_problem(command: str) -> str | None:
    """Why the shell would do more than run one command with these words, if it would."""
    quote = ""
    for char in command:
        if quote == "'":
            quote = "" if char == "'" else quote
        elif quote == '"':
            if char in "$`\\":
                return f"{char!r} inside double quotes is expanded by the shell"
            quote = "" if char == '"' else quote
        elif char in "'\"":
            quote = char
        elif char in "$`\\;&|<>()\n\r":
            return f"{char!r} lets the shell run or redirect more than one curl"
        elif char in "{}*?[":
            return f"{char!r} outside quotes lets the shell turn one word into others"
    if quote:
        return "a quote is not closed"
    if "\n" in command or "\r" in command:
        return "the command spans several lines"
    return None


def _words(command: str) -> list[str]:
    """The words the shell would pass on. Only called once _shell_problem() found nothing."""
    return shlex.split(command)


def _options(words: list[str]) -> tuple[list[tuple[str, str | None]], list[str]]:
    """Split curl's arguments into (option, value) pairs and URLs."""
    options: list[tuple[str, str | None]] = []
    urls: list[str] = []
    index, ended = 0, False
    while index < len(words):
        word = words[index]
        index += 1
        if ended or not word.startswith("-") or word == "-":
            urls.append(word)
        elif word == "--":
            ended = True
        elif word.startswith("--"):
            name, _, inline = word.partition("=")
            if "=" in word:
                options.append((name, inline))
            elif name in _LONG_WITH_VALUE and index < len(words):
                options.append((name, words[index]))
                index += 1
            else:
                options.append((name, None))
        else:
            for position, letter in enumerate(word[1:], start=1):
                if letter in _SHORT_WITH_VALUE:
                    value = word[position + 1 :]
                    if not value and index < len(words):
                        value = words[index]
                        index += 1
                    options.append((f"-{letter}", value))
                    break
                options.append((f"-{letter}", None))
    return options, urls


def _value_problem(name: str, value: str | None) -> str | None:  # noqa: PLR0911
    if value is None:
        return None
    long_name = _SHORT_NAMES.get(name.lstrip("-"), name) if len(name) == 2 else name
    if value.startswith("@"):
        return f"{name} @... reads a local file"
    if long_name in ("--data-urlencode", "--url-query") and "@" in value.split("=", 1)[0]:
        return f"{name} name@... reads a local file"
    if long_name == "--write-out" and "%output{" in value:
        return f"{name} %output{{...}} writes a local file"
    if long_name in ("--form", "--form-string") and ("=@" in value or "=<" in value):
        return f"{name} with =@ or =< attaches a local file"
    if long_name == "--cookie" and "=" not in value:
        return f"{name} without name=value reads cookies from a local file"
    return None


def _url_problem(url: str, hosts: set[str] | None) -> str | None:
    if any(char.isspace() for char in url) or "\\" in url:
        return f"{url!r} is not a plain URL"
    with_scheme = url if "://" in url else f"http://{url}"
    parts = urlsplit(with_scheme)
    if parts.scheme.lower() not in _SCHEMES:
        return f"{parts.scheme}:// is not allowed, only http and https"
    host = (parts.hostname or "").lower()
    if not host:
        return f"{url!r} has no host"
    if hosts is not None and host not in hosts:
        return f"{host} is not one of the targets ({', '.join(sorted(hosts)) or 'none'})"
    return None


def check(command: str, hosts: list[str] | None = None) -> str | None:  # noqa: PLR0911
    """Why this shell command may not run, or None if it is one plain curl request.

    `hosts` are the target host names. None skips the host check; an empty list allows none.
    """
    problem = _shell_problem(command.strip())
    if problem:
        return problem
    words = _words(command)
    if not words or words[0] != "curl":
        return "only curl may run"
    options, urls = _options(words[1:])
    allowed = {host.lower() for host in hosts} if hosts is not None else None
    for name, value in options:
        if name == "--url" and value is not None:
            urls.append(value)
            continue
        if name in _REFUSED:
            return f"{name} {_REFUSED[name]}"
        if name.startswith("--expand-"):
            return f"{name} uses variables"
        problem = _value_problem(name, value)
        if problem:
            return problem
    if not urls:
        return "no URL to request"
    for url in urls:
        problem = _url_problem(url, allowed)
        if problem:
            return problem
    return None


def target_hosts(targets_info: list[dict[str, Any]]) -> list[str]:
    """The host names of the web and IP targets. Code on disk and repositories have none."""
    hosts = []
    for target in targets_info:
        details = target.get("details", {})
        if details.get("target_url"):
            hosts.append(urlsplit(details["target_url"]).hostname or "")
        elif details.get("target_ip"):
            hosts.append(details["target_ip"])
    return sorted({host.lower() for host in hosts if host})


def hook_settings(hosts: list[str] | None) -> dict[str, Any]:
    """Claude Code settings that run check() before every Bash command."""
    command = [sys.executable, "-m", "securityvalley.interface.curl_guard"]
    if hosts is not None:
        command += ["--hosts", ",".join(hosts)]
    hook = {"type": "command", "command": " ".join(shlex.quote(word) for word in command)}
    return {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}}


def main(argv: list[str]) -> int:
    """The hook: read the tool call, exit 2 with the reason to refuse it. Fails closed."""
    try:
        hosts = None
        if "--hosts" in argv:
            listed = argv[argv.index("--hosts") + 1]
            hosts = [host for host in listed.split(",") if host]
        call = json.load(sys.stdin)
        if call.get("tool_name") != "Bash":
            return 0
        problem = check(str(call.get("tool_input", {}).get("command", "")), hosts)
    except Exception as e:  # noqa: BLE001
        problem = f"the command could not be checked ({type(e).__name__})"
    if problem:
        reason = f"Refused by Security Valley: {problem}. Use one plain curl to a target, with"
        sys.stderr.write(f"{reason} URLs and data in single quotes.\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
