"""Runs confined programs: takes a turn, watches the limits, and ends everything it started."""

import asyncio
import contextlib
import json
import os
import re
import signal
import sys
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from pathlib import Path

from .confinement import Program, launch_spec
from .errors import Conflict, CouldNotProcess, NotFound, NotStarted
from .launcher import Spec
from .output import Captured, capture
from .processes import children, kill_descendants, threads_below
from .settings import Settings
from .tree import has_room, new_name, remove, reopen

_SHARED_FOLDERS = (Path("/dev/shm"), Path("/tmp"))
_LOOK_EVERY_S = 0.25  # at what a program can use up quickly: the volume, and processes
_MEMORY_EVENTS = (
    Path("/sys/fs/cgroup/memory.events"),
    Path("/sys/fs/cgroup/memory/memory.oom_control"),
)


@dataclass(frozen=True)
class Outcome:
    exit_code: int | None
    stdout: Captured
    stderr: Captured
    stopped_by: str  # "" | "timeout" | "cancel" | "disk" | "processes"
    out_of_memory: bool
    duration_ms: int
    processes_left: int


@dataclass
class _Run:
    job: str
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    ended: asyncio.Event = field(default_factory=asyncio.Event)
    processes_left: int = 0


class Runner:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._slots = asyncio.Semaphore(settings.concurrency)
        # Ports are shared by the whole container, so only one run at a time may use them.
        # That is what keeps one job from reading another job's local server.
        self._loopback = asyncio.Lock()
        self._spawning = asyncio.Lock()
        self._runs: dict[tuple[str, str], _Run] = {}
        self._launchers: set[int] = set()

    @property
    def running(self) -> int:
        return len(self._launchers)

    @property
    def waiting(self) -> int:
        return len(self._runs) - len(self._launchers)

    @property
    def busy_jobs(self) -> set[str]:
        return {run.job for run in self._runs.values()}

    async def run(self, job: str, run_id: str, program: Program) -> Outcome:
        """Wait for a turn, run to the end or a limit, and return with nothing left running."""
        key = (job, run_id)
        if key in self._runs:
            raise Conflict(f"A run with id {run_id!r} is already under way.", run_id=run_id)
        run = self._runs[key] = _Run(job)
        try:
            async with self._turn(program.loopback, run.stop) as granted:
                if not granted:
                    return _never_started()
                work = asyncio.create_task(self._execute(program, run))
                try:
                    return await asyncio.shield(work)
                except asyncio.CancelledError:
                    run.stop.set()
                    # Asked again or not, leave only when nothing is running any more.
                    while not work.done():
                        with contextlib.suppress(asyncio.CancelledError):
                            await asyncio.wait({work})
                    raise
        finally:
            del self._runs[key]
            run.ended.set()
            if not self._runs:
                await asyncio.to_thread(_clear_shared_folders, time.time())

    async def cancel(self, job: str, run_id: str) -> int:
        """End a run and return once it is gone, with the number of processes that survived."""
        run = self._runs.get((job, run_id))
        if run is None:
            raise NotFound(f"Run {run_id!r} is not under way.", run_id=run_id)
        run.stop.set()
        await run.ended.wait()
        return run.processes_left

    async def cancel_all(self, job: str | None = None) -> None:
        runs = [run for run in self._runs.values() if job in (None, run.job)]
        for run in runs:
            run.stop.set()
        for run in runs:
            await run.ended.wait()

    @contextlib.asynccontextmanager
    async def _turn(self, loopback: bool, stop: asyncio.Event) -> AsyncGenerator[bool]:
        """Yield True with a slot held, or False when the run was cancelled while it waited."""
        locks = [self._loopback, self._slots] if loopback else [self._slots]
        held: list[asyncio.Lock | asyncio.Semaphore] = []
        try:
            for lock in locks:
                if not await _acquire(lock, stop):
                    yield False
                    return
                held.append(lock)
            yield True
        finally:
            for lock in reversed(held):
                lock.release()

    async def _execute(self, program: Program, run: _Run) -> Outcome:
        scratch = self._settings.scratch / f"run-{new_name()}"
        try:
            spec = await asyncio.to_thread(launch_spec, program, self._settings, scratch)
            ooms = _out_of_memory_kills()
            started = time.monotonic()
            process, report = await self._spawn(spec)
            try:
                limit = self._settings.max_output_bytes
                assert process.stdin and process.stdout and process.stderr
                feeding = asyncio.create_task(_feed(process.stdin, program.stdin))
                stdout = asyncio.create_task(capture(process.stdout, limit))
                stderr = asyncio.create_task(capture(process.stderr, limit))
                stopped_by = await self._watch(process, program, run.stop)
                if stopped_by:
                    await _end(process)
                ending = _read_report(report)
                if ending.exit_code is None:
                    # The launcher itself ended; what it was holding is ours now.
                    ending.exit_code, ending.left = -9, await self._kill_strays(process.pid)
                await asyncio.gather(feeding, stdout, stderr)
            finally:
                os.close(report)
                self._launchers.discard(process.pid)
        finally:
            await asyncio.to_thread(self._clean_up, scratch)
        if ending.error:
            raise CouldNotProcess(ending.error)
        if process.returncode and process.returncode > 0 and not stopped_by:
            # It was not killed, so it failed by itself, which would look like the program failing.
            raise NotStarted("The program did not start. The sandbox has too much to do at once.")
        run.processes_left = ending.left
        failed_alone = ending.exit_code != 0 and not stopped_by
        return Outcome(
            exit_code=ending.exit_code,
            stdout=stdout.result(),
            stderr=stderr.result(),
            stopped_by=stopped_by,
            out_of_memory=failed_alone and _out_of_memory_kills() > ooms,
            duration_ms=round((time.monotonic() - started) * 1000),
            processes_left=run.processes_left,
        )

    def _clean_up(self, scratch: Path) -> None:
        reopen(self._settings.workspaces, self._settings.scratch)
        remove(scratch)

    async def _spawn(self, spec: Spec) -> tuple[asyncio.subprocess.Process, int]:
        report, report_end = os.pipe()
        with os.fdopen(os.memfd_create("spec"), "wb") as spec_file:
            spec_file.write(spec.to_json())
            spec_file.flush()
            spec_file.seek(0)
            async with self._spawning:
                process = await asyncio.create_subprocess_exec(
                    *(sys.executable, "-I", "-X", "utf8", "-m", "dobby_sandbox.launcher"),
                    *(str(spec_file.fileno()), str(report_end)),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    pass_fds=(spec_file.fileno(), report_end),
                    start_new_session=True,
                    env={},
                )
                self._launchers.add(process.pid)
        os.close(report_end)
        return process, report

    async def _watch(
        self, process: asyncio.subprocess.Process, program: Program, stop: asyncio.Event
    ) -> str:
        """Return "" when the program ended by itself, or the reason why it must be ended."""
        deadline = time.monotonic() + program.timeout_s
        ended = asyncio.create_task(process.wait())
        stopped = asyncio.create_task(stop.wait())
        try:
            while True:
                pause = min(_LOOK_EVERY_S, max(0.0, deadline - time.monotonic()))
                await asyncio.wait({ended, stopped}, timeout=pause, return_when="FIRST_COMPLETED")
                if ended.done():
                    return ""
                if stopped.done():
                    return "cancel"
                if time.monotonic() >= deadline:
                    return "timeout"
                settings = self._settings
                if program.may_write and not has_room(
                    settings.workspaces, settings.min_free_bytes, settings.min_free_files
                ):
                    return "disk"
                # Counted here, because the kernel's limit for a user (RLIMIT_NPROC) counts what
                # that user runs in every container of the machine.
                if threads_below(process.pid) > settings.max_processes:
                    return "processes"
        finally:
            ended.cancel()
            stopped.cancel()

    async def _kill_strays(self, launcher: int) -> int:
        """End processes that lost their launcher and were therefore handed to the service."""
        async with self._spawning:
            self._launchers.discard(launcher)
            return await asyncio.to_thread(_kill_children_except, frozenset(self._launchers))


async def _acquire(lock: asyncio.Lock | asyncio.Semaphore, stop: asyncio.Event) -> bool:
    acquiring = asyncio.create_task(lock.acquire())
    stopping = asyncio.create_task(stop.wait())
    granted = False
    try:
        await asyncio.wait({acquiring, stopping}, return_when="FIRST_COMPLETED")
        granted = acquiring.done() and not stop.is_set()
        return granted
    finally:
        stopping.cancel()
        if not granted and acquiring.done():
            lock.release()
        elif not granted:
            acquiring.cancel()


async def _feed(stream: asyncio.StreamWriter, data: bytes) -> None:
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        stream.write(data)
        await stream.drain()
    stream.close()
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        await stream.wait_closed()


async def _end(process: asyncio.subprocess.Process) -> None:
    """Kill what the launcher started, then let it collect the remains and report."""
    for _ in range(50):
        try:
            await asyncio.to_thread(kill_descendants, process.pid)
        except RuntimeError:  # what has to end has left no room for another thread
            kill_descendants(process.pid)
        with contextlib.suppress(TimeoutError):
            # The program may only just be starting, so look again until the launcher is done.
            await asyncio.wait_for(process.wait(), 0.1)
            return
    process.kill()
    await process.wait()


def _never_started() -> Outcome:
    nothing = Captured("", truncated=False)
    return Outcome(None, nothing, nothing, "cancel", False, 0, 0)


@dataclass
class _Ending:
    """What the launcher wrote before it left. Without an exit code it was killed itself."""

    exit_code: int | None = None
    left: int = 0
    error: str = ""


def _read_report(report: int) -> _Ending:
    os.set_blocking(report, False)
    facts = {}
    with contextlib.suppress(BlockingIOError):
        for line in os.read(report, 65536).splitlines():
            facts.update(json.loads(line))
    return _Ending(**facts)


def _kill_children_except(launchers: frozenset[int]) -> int:
    """Children of the ones we end are handed to us in turn, so look until there are none."""
    left = 0
    while strays := children(os.getpid()) - launchers:
        for pid in strays:
            left += kill_descendants(pid)
            with contextlib.suppress(ProcessLookupError, ChildProcessError):
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
    return left


def _out_of_memory_kills() -> int:
    for path in _MEMORY_EVENTS:
        with contextlib.suppress(OSError):
            if match := re.search(r"^oom_kill (\d+)", path.read_text(), re.MULTILINE):
                return int(match[1])
    return 0


def _clear_shared_folders(idle_since: float) -> None:
    """Remove what ended programs left in shared memory and /tmp, but nothing newer."""
    for folder in _SHARED_FOLDERS:
        for entry in folder.iterdir():
            with contextlib.suppress(OSError):
                if entry.lstat().st_ctime < idle_since:
                    entry.unlink()
