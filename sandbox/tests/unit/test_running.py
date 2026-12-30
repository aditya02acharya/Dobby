import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from dobby_sandbox import runner
from dobby_sandbox.confinement import Program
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
