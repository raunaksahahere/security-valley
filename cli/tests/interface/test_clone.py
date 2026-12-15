"""Cloning a repository target."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from securityvalley.interface import utils


def test_the_url_is_never_read_as_a_git_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def run(command: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(utils.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(utils.subprocess, "run", run)
    url = "--upload-pack=touch /tmp/pwned;.git"
    utils.clone_repository(url, "run")
    (command,) = calls
    assert command[1:4] == ["clone", "--", url]
