"""Find and end every process a program started, including ones that detached themselves.

Standard library only: shared by the service and by the launcher.
"""

import ctypes
import os
import signal
import time
from pathlib import Path

_PR_SET_DUMPABLE = 4
_PR_SET_CHILD_SUBREAPER = 36
_libc = ctypes.CDLL(None, use_errno=True)


def adopt_orphans() -> None:
    """Descendants whose parent exits become children of this process instead of escaping."""
    _libc.prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)


def hide_from_peers() -> None:
    """Stop processes with the same user id from reading this one's memory and environment."""
    _libc.prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0)


def children(pid: int) -> set[int]:
    return set(_family()[0].get(pid, ()))


def descendants(root: int) -> set[int]:
    """Live processes below `root`. Zombies are left out: they can no longer do anything."""
    family, zombies = _family()
    found: set[int] = set()
    queue = [root]
    while queue:
        new = set(family.get(queue.pop(), ())) - found
        found |= new
        queue.extend(new)
    return found - zombies


def kill_descendants(root: int, patience_s: float = 5.0) -> int:
    """Kill everything below `root` and return how many processes are still alive afterwards."""
    deadline = time.monotonic() + patience_s
    while alive := descendants(root):
        # Freezing first means a process that keeps forking cannot outrun the kill.
        frozen: set[int] = set()
        while new := descendants(root) - frozen:
            _signal_all(new, signal.SIGSTOP)
            frozen |= new
        _signal_all(frozen, signal.SIGKILL)
        if time.monotonic() > deadline:
            return len(alive)
        time.sleep(0.005)
    return 0


def _signal_all(pids: set[int], number: signal.Signals) -> None:
    for pid in pids:
        try:
            os.kill(pid, number)
        except ProcessLookupError:
            continue


def _family() -> tuple[dict[int, list[int]], set[int]]:
    """Every process by parent, and the ones that have ended but were not collected yet."""
    family: dict[int, list[int]] = {}
    zombies: set[int] = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(errors="replace")
        except OSError:
            continue
        # The command name is in parentheses and may itself contain spaces and parentheses.
        state, parent = stat[stat.rindex(")") + 2 :].split()[:2]
        pid = int(entry.name)
        family.setdefault(int(parent), []).append(pid)
        if state in "ZX":
            zombies.add(pid)
    return family, zombies
