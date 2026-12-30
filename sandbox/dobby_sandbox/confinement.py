"""What each kind of program may reach. The paths are those of the sandbox image."""

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .landlock import Rules
from .launcher import Spec
from .settings import Settings

AGENT_PYTHON = "/opt/agent/bin/python"
WORKERS = Path("/opt/workers")
_HOME_TEMPLATE = Path("/opt/home")

_SYSTEM = [
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
    "/etc",
    "/opt/agent",
    "/opt/axe",
    "/opt/browsers",
    "/opt/workers",
    "/var/cache/fontconfig",
    "/var/lib/libreoffice",
    "/var/spool/libreoffice",
    "/sys/devices/system",
    "/sys/fs/cgroup",
    # Chromium reads its own entries, whose numbers cannot be known in advance. Landlock still
    # refuses other jobs' memory, environment and open files there, but not their command lines.
    "/proc",
]
_DEVICES = ["/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom", "/dev/tty"]
_ENVIRONMENT = {
    "PATH": "/opt/agent/bin:/usr/local/bin:/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "MPLBACKEND": "Agg",
    "PLAYWRIGHT_BROWSERS_PATH": "/opt/browsers",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONUNBUFFERED": "1",
}


@dataclass(frozen=True)
class Program:
    argv: list[str]  # or, when `script` is given, nothing
    cwd: Path
    timeout_s: float
    read: list[Path] = field(default_factory=list)
    write: list[Path] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    script: str = ""  # run by bash from a file: other jobs could read it on a command line
    stdin: bytes = b""
    loopback: bool = False
    may_write: bool = True  # False: files can be read and deleted, but none can grow


def launch_spec(program: Program, settings: Settings, scratch: Path) -> Spec:
    """How to start the program. Fills `scratch`, its new home and temporary folder."""
    scratch.mkdir(mode=0o700)
    home = scratch / "home"
    if _HOME_TEMPLATE.is_dir():
        shutil.copytree(_HOME_TEMPLATE, home)
    else:
        home.mkdir()
    argv = program.argv
    if program.script:
        script = scratch / "script"
        script.write_text(program.script)
        argv = ["/bin/bash", str(script)]
    return Spec(
        argv=argv,
        cwd=str(program.cwd),
        env={
            **_ENVIRONMENT,
            "HOME": str(home),
            "TMPDIR": str(scratch),
            **program.env,
        },
        limits={
            "RLIMIT_CORE": 0,
            "RLIMIT_FSIZE": settings.max_job_bytes if program.may_write else 0,
            "RLIMIT_NOFILE": 4096,
            "RLIMIT_NPROC": settings.max_processes,
        },
        rules=Rules(
            read=[*_SYSTEM, *map(str, program.read)],
            write=[str(scratch), *map(str, program.write)],
            devices=_DEVICES,
            unlisted=["/dev/shm"],
            sockets=["/tmp"],
            tcp=program.loopback,
        ),
    )
