import asyncio
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from dobby_sandbox import runner
from dobby_sandbox.confinement import Program
from dobby_sandbox.errors import NotStarted
from dobby_sandbox.output import capture
from dobby_sandbox.processes import descendants, kill_descendants
from dobby_sandbox.settings import Settings


def test_capture_keeps_both_ends() -> None:
    async def read(data: bytes, limit: int):
        stream = asyncio.StreamReader()
        stream.feed_data(data)
        stream.feed_eof()
        return await capture(stream, limit)

    short = asyncio.run(read(b"0123456789", 10))
    assert (short.text, short.truncated) == ("0123456789", False)
    long = asyncio.run(read(b"start" + b"." * 300_000 + b"end!!", 10))
    assert long.text == "start\n[... 300000 bytes left out ...]\nend!!"
    assert long.truncated


def test_kill_reaches_children_in_sessions_of_their_own() -> None:
    script = "import subprocess as s, time; s.Popen(['setsid', 'sleep', '987']); time.sleep(987)"
    parent = subprocess.Popen([sys.executable, "-c", script])
    try:
        deadline = time.monotonic() + 10
        while not descendants(parent.pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert descendants(parent.pid)
        assert kill_descendants(parent.pid) == 0
        assert descendants(parent.pid) == set()
        assert parent.poll() is None
    finally:
        parent.kill()
        parent.wait()


def test_a_program_is_ended_for_its_own_processes_and_not_for_those_of_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "_SHARED_FOLDERS", ())
    settings = Settings(token="t", workspaces=tmp_path, min_free_bytes=0, max_processes=20)
    settings.scratch.mkdir()

    async def scenario() -> tuple[str, ...]:
        running = runner.Runner(settings)

        async def start(processes: int) -> str:
            script = f"for n in $(seq {processes}); do sleep 2 & done; wait"
            program = Program(
                argv=["bash", "-c", script], cwd=tmp_path, timeout_s=60, write=[tmp_path]
            )
            return (await running.run("job", f"run-{processes}", program)).stopped_by

        return tuple(await asyncio.gather(*map(start, (15, 16, 40))))

    assert asyncio.run(scenario()) == ("", "", "processes")


def test_the_container_has_room_for_every_run() -> None:
    root = Path(__file__).parents[3]
    settings = Settings(token="t")
    for file in ("compose.yaml", "sandbox/compose.test.yaml", "backend/tests/support/sandbox.py"):
        found = re.search(r"pids[_-]limit\W+(\d+)", (root / file).read_text())
        assert found, file
        assert int(found[1]) > settings.concurrency * settings.max_processes + 200, file


def test_a_program_that_could_not_be_started_is_not_one_that_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As when a neighbour has taken all processes. A test would otherwise count as failed."""
    monkeypatch.setattr(runner, "_SHARED_FOLDERS", ())
    launcher = Mock(to_json=lambda: b"what makes the launcher fail by itself")
    monkeypatch.setattr(runner, "launch_spec", lambda *_: launcher)
    settings = Settings(token="t", workspaces=tmp_path, min_free_bytes=0)
    settings.scratch.mkdir()
    program = Program(argv=["true"], cwd=tmp_path, timeout_s=60, write=[tmp_path])
    with pytest.raises(NotStarted):
        asyncio.run(runner.Runner(settings).run("job", "run", program))


def test_an_impatient_caller_cannot_leave_a_program_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelled twice, as when the caller hangs up while the service is shutting down."""
    monkeypatch.setattr(runner, "_SHARED_FOLDERS", ())
    settings = Settings(token="t", workspaces=tmp_path, min_free_bytes=0)
    settings.scratch.mkdir()

    async def scenario() -> set[int]:
        running = runner.Runner(settings)
        program = Program(argv=["sleep", "987"], cwd=tmp_path, timeout_s=60, write=[tmp_path])
        task = asyncio.create_task(running.run("job", "run", program))
        await asyncio.sleep(0)
        for _ in range(20):
            await asyncio.sleep(0.02)
            task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return descendants(os.getpid())

    assert asyncio.run(scenario()) == set()


def test_a_program_ends_before_its_empty_files_use_up_the_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They take no space, yet a disk without room for one more file stops everything on it."""
    monkeypatch.setattr(runner, "_SHARED_FOLDERS", ())
    left = os.statvfs(tmp_path).f_favail
    if not left:
        pytest.skip("this file system does not count its files")
    settings = Settings(token="t", workspaces=tmp_path, min_free_bytes=0, min_free_files=left * 2)
    settings.scratch.mkdir()

    async def scenario() -> str:
        program = Program(argv=["sleep", "987"], cwd=tmp_path, timeout_s=60, write=[tmp_path])
        return (await runner.Runner(settings).run("job", "run", program)).stopped_by

    assert asyncio.run(scenario()) == "disk"
