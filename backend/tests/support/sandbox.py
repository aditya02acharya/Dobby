"""The real sandbox image, restricted as in production, for a test run.

One difference: in production its network leads nowhere at all. Here the tests are outside of
Docker and have to reach it, so its port is published on this machine. That programs in it cannot
use a network is tested with the service itself, in `sandbox/tests`.
"""

import secrets
import subprocess
from collections.abc import Generator
from contextlib import contextmanager

IMAGE = "dobby-sandbox:latest"
_RESTRICTIONS = [
    "--init", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
    "--user", "10001:10001", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
    "--pids-limit", "512", "--memory", "3g", "--cpus", "2",
]  # fmt: skip


def available() -> bool:
    try:
        return _docker("image", "inspect", IMAGE).returncode == 0
    except FileNotFoundError:
        return False


@contextmanager
def running_sandbox() -> Generator[tuple[str, str]]:
    """The address and the token of a sandbox that is still starting."""
    token = secrets.token_hex(16)
    name = f"dobby-client-test-{secrets.token_hex(4)}"
    started = _docker(
        "run", "--detach", "--rm", "--name", name, "--publish", "127.0.0.1::8070",
        "--volume", "/workspaces", "--env", f"DOBBY_SANDBOX_TOKEN={token}", *_RESTRICTIONS, IMAGE,
    )  # fmt: skip
    if started.returncode:
        raise RuntimeError(started.stderr)
    try:
        address = _docker("port", name, "8070/tcp").stdout.splitlines()[0]
        yield f"http://{address}", token
    finally:
        _docker("rm", "--force", "--volumes", name)


def _docker(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *arguments], capture_output=True, text=True, check=False)
