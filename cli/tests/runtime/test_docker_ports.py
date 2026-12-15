"""The sandbox's ports are only published where the CLI needs them."""

import pytest

from securityvalley.runtime.docker_runtime import DockerRuntime


def _runtime() -> DockerRuntime:
    return DockerRuntime.__new__(DockerRuntime)  # no Docker daemon needed


@pytest.mark.parametrize("docker_host", ["", "unix:///var/run/docker.sock"])
def test_local_docker_publishes_on_this_computer_only(
    docker_host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCKER_HOST", docker_host)
    assert _runtime()._published(48123) == ("127.0.0.1", 48123)


def test_remote_docker_keeps_the_port_reachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://10.0.0.5:2375")
    assert _runtime()._published(48123) == 48123
