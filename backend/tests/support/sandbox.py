"""The real sandbox image, restricted as in production, for a test run.

Two differences. In production its network leads nowhere at all. Here the tests are outside of
Docker and have to reach it, so its port is published on this machine. That programs in it cannot
use a network is tested with the service itself, in `sandbox/tests`. And the kernel counts the
processes of a user over all containers, so the limit that the service sets for its programs would
be shared by every sandbox on this machine. Here only the limit of the container holds.
"""

import os
import secrets
import socket
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager

import httpx2

from .postgres import LONGEST_RUN

IMAGE = os.environ.get("TEST_SANDBOX_IMAGE") or "dobby-sandbox:latest"
_RESTRICTIONS = [
    "--init", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
    "--user", "10001:10001", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
    "--pids-limit", "512", "--env", "DOBBY_SANDBOX_MAX_PROCESSES=4096",
    "--memory", "3g", "--cpus", "2",
]  # fmt: skip


def available() -> bool:
    try:
        return _docker("image", "inspect", IMAGE).returncode == 0
    except FileNotFoundError:
        return False


@contextmanager
def running_sandbox(name: str = "") -> Generator[tuple[str, str]]:
    """The address and the token of a sandbox that answers.

    Its port is chosen here and not by Docker, which would choose another one at a restart.
    """
    token = secrets.token_hex(16)
    name = name or f"dobby-client-test-{secrets.token_hex(4)}"
    port = _free_port()
    started = _docker(
        "run", "--detach", "--rm", "--label", "dobby-test", "--name", name,
        "--publish", f"127.0.0.1:{port}:8070", "--volume", "/workspaces",
        "--env", f"DOBBY_SANDBOX_TOKEN={token}", *_RESTRICTIONS, "--entrypoint", "timeout", IMAGE,
        LONGEST_RUN, "python", "-m", "dobby_sandbox",
    )  # fmt: skip
    if started.returncode:
        raise RuntimeError(started.stderr)
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_until_ready(url)
        yield url, token
    finally:
        _docker("rm", "--force", "--volumes", name)


def restart(name: str) -> None:
    """At once, whatever it is doing, and with the files in the workspaces kept."""
    done = _docker("restart", "--timeout", "0", name)
    if done.returncode:
        raise RuntimeError(done.stderr)


def _wait_until_ready(url: str) -> None:
    deadline = time.monotonic() + 60
    while True:
        try:
            if httpx2.get(f"{url}/health", timeout=2).is_success:
                return
        except httpx2.HTTPError:
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("The sandbox did not start within a minute.")
        time.sleep(0.2)


def _free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        return listener.getsockname()[1]


def _docker(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *arguments], capture_output=True, text=True, check=False)
