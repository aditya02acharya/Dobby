"""Runs one untrusted program: `python -m dobby_sandbox.launcher <spec fd> <report fd>`.

The launcher stays outside the confinement as the parent of everything the program starts, so
that nothing can outlive the run. Standard library only, to start quickly.
"""

import json
import os
import resource
import sys
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path

from .landlock import Rules, restrict
from .processes import adopt_orphans, hide_from_peers, kill_descendants
from .socket_filter import refuse_multipath_tcp


@dataclass(frozen=True)
class Spec:
    argv: list[str]
    cwd: str
    env: dict[str, str]
    limits: dict[str, int]  # RLIMIT_* name -> value
    rules: Rules

    def to_json(self) -> bytes:
        return json.dumps(asdict(self)).encode()

    @staticmethod
    def from_json(data: bytes) -> Spec:
        fields = json.loads(data)
        rules = Rules(**fields.pop("rules"))
        return Spec(rules=rules, **fields)


def main() -> None:
    spec_fd, report_fd = int(sys.argv[1]), int(sys.argv[2])
    with os.fdopen(spec_fd, "rb") as stream:
        spec = Spec.from_json(stream.read())
    os.set_inheritable(report_fd, False)
    adopt_orphans()
    program = os.fork()
    if program == 0:
        _become(spec, report_fd)
    hide_from_peers()
    # Only the program may hold the output pipes; otherwise the reader would wait for us.
    null = os.open(os.devnull, os.O_RDWR)
    for standard in (0, 1, 2):
        os.dup2(null, standard)
    status = _wait_for(program)
    left = kill_descendants(os.getpid())
    _collect_the_dead()
    _report(report_fd, exit_code=os.waitstatus_to_exitcode(status), left=left)


def _become(spec: Spec, report_fd: int) -> None:
    """Turn this process into the program. Never returns."""
    stage = "The sandbox could not prepare the run"
    try:
        # When memory runs out the kernel should end this program, not the service.
        Path("/proc/self/oom_score_adj").write_text("1000")
        for name, value in spec.limits.items():
            resource.setrlimit(getattr(resource, name), (value, value))
        os.chdir(spec.cwd)
        restrict(spec.rules)
        if not spec.rules.tcp:
            refuse_multipath_tcp()
        stage = f"Could not start {spec.argv[0]!r}"
        os.execvpe(spec.argv[0], spec.argv, spec.env)
    except BaseException as error:
        # Nobody reads the pipe before the end, so the message has to fit in it.
        _report(report_fd, error=f"{stage}: {error}"[:1000])
        os._exit(127)


def _wait_for(program: int) -> int:
    while True:
        pid, status = os.wait()  # also collects orphans that were handed to us
        if pid == program:
            return status


def _collect_the_dead() -> None:
    """Ended processes keep their number until their parent asks, and numbers are limited."""
    with suppress(ChildProcessError):
        while os.waitpid(-1, os.WNOHANG) != (0, 0):
            continue


def _report(report_fd: int, **fields: str | int) -> None:
    os.write(report_fd, json.dumps(fields).encode() + b"\n")


if __name__ == "__main__":
    main()
