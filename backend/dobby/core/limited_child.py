"""The child's side of `limited`. It is loaded for every file, so it imports next to nothing."""

import json
import resource
import sys
from dataclasses import dataclass

_WORKING_SHARE = 0.75  # of the time allowed, after which a reader hands in what it has


@dataclass(frozen=True)
class Task:
    request: bytes
    until: float  # when to stop with what there is, in processor seconds


def begin() -> Task:
    """Call first: puts the limits on this process, then reads what it was asked."""
    limits = json.loads(sys.stdin.buffer.readline())
    _limit(limits["memory_bytes"], limits["seconds"])
    return Task(sys.stdin.buffer.read(), limits["seconds"] * _WORKING_SHARE)


def _limit(memory_bytes: int, seconds: int) -> None:
    limits = {
        resource.RLIMIT_AS: memory_bytes,
        resource.RLIMIT_CPU: seconds,
        resource.RLIMIT_FSIZE: 0,  # it has no business writing files
        resource.RLIMIT_CORE: 0,
        resource.RLIMIT_NOFILE: 128,
    }
    for limit, value in limits.items():
        try:
            resource.setrlimit(limit, (value, value))
        except ValueError, OSError:  # macOS refuses some of them; the image is Linux
            continue
