"""Find and end every process a program started, including ones that detached themselves.

Standard library only: shared by the service and by the launcher.
"""

import ctypes
import os
import signal
import time
from dataclasses import dataclass, field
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
    return set(_table().children.get(pid, ()))


def descendants(root: int) -> set[int]:
    """Live processes below `root`. Zombies are left out: they can no longer do anything."""
    table = _table()
    return table.below(root) - table.zombies


def threads_below(root: int) -> int:
    """How much of the container's `pids_limit` the processes below `root` take. That counts every
    thread, and also a zombie."""
    table = _table()
    return sum(table.threads[pid] for pid in table.below(root))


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


@dataclass
class _Table:
    """Every process there is."""

    children: dict[int, list[int]] = field(default_factory=dict)
    threads: dict[int, int] = field(default_factory=dict)
    zombies: set[int] = field(default_factory=set)  # ended, and not collected yet

    def below(self, root: int) -> set[int]:
        found: set[int] = set()
        queue = [root]
        while queue:
            new = set(self.children.get(queue.pop(), ())) - found
            found |= new
            queue.extend(new)
        return found


def _table() -> _Table:
    table = _Table()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(errors="replace")
        except OSError:
            continue
        # The command name is in parentheses and may itself contain spaces and parentheses.
        fields = stat[stat.rindex(")") + 2 :].split()
        state, parent, pid = fields[0], int(fields[1]), int(entry.name)
        table.children.setdefault(parent, []).append(pid)
        table.threads[pid] = max(1, int(fields[17]))
        if state in "ZX":
            table.zombies.add(pid)
    return table
