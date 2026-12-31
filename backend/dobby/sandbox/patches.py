"""Differences between two folders in the sandbox, found and applied by git.

Whatever a program left there, git is not in a repository of its own here: the settings and
attributes of one could change what it reports.
"""

import shlex
from collections.abc import Mapping
from dataclasses import dataclass

from .client import Sandbox
from .errors import CouldNotProcess, SandboxTooLarge
from .models import ExecResult

BEFORE, AFTER = "a", "b"  # the names git gives the two sides, and so those of the folders
_NO_REPOSITORY = {
    "GIT_DIR": "/nonexistent",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
}
_DIFF = (
    "git diff --no-index --no-ext-diff --no-textconv --no-renames --no-prefix --no-color "
    "--diff-algorithm=histogram"
)
_WHOLE_FILES = 10_000_000  # lines around each change
_SECONDS = 300
_LONGEST_DRAWN = 50 * 1024**2  # bytes of the listing with every line
_NOWHERE = "/dev/null"
_TOP = "top"


@dataclass(frozen=True)
class Compared:
    """One file that differs."""

    path: str
    status: str  # "changed" | "added" | "removed"
    added: int  # lines; none are counted in a file that is not text
    removed: int


@dataclass(frozen=True)
class Difference:
    patch: bytes  # empty when nothing differs
    files: tuple[Compared, ...]
    drawn: bytes  # the changed files whole, in the same order, as `git diff` writes them


async def patch(sandbox: Sandbox, job_id: str, folder: str) -> bytes:
    """What turns the folder `a` in `folder` into `b`. Empty when nothing differs."""
    await _diff(sandbox, job_id, folder, {"patch": "--binary --full-index"})
    return await sandbox.get(job_id, _inside(folder, "patch"))


async def difference(sandbox: Sandbox, job_id: str, top: str = "") -> Difference:
    """The same for a whole workspace, with what to show of it. The patch is one for the folder
    `top`, which both sides consist of. It is moved for that, so the workspace is used up."""
    asked = {
        "names": "--numstat -z",
        "drawn": f"--unified={_WHOLE_FILES}",
    }
    await _diff(sandbox, job_id, "", asked)
    if top:
        sides = [[f"{side}/{top}", f"{_TOP}/{side}"] for side in (BEFORE, AFTER)]
        lines = [f"mkdir {_TOP}", *(shlex.join(["mv", "--", *side]) for side in sides)]
        moved = await sandbox.exec(job_id, ["bash", "-ec", "\n".join(lines)])
        if not moved.ok:
            raise CouldNotProcess(f"The files could not be compared. {_last_line(moved)}".strip())
    try:
        drawn = await sandbox.get(job_id, "drawn", max_bytes=_LONGEST_DRAWN)
    except SandboxTooLarge:
        drawn = b""
    return Difference(
        patch=await patch(sandbox, job_id, _TOP if top else ""),
        files=_compared(await sandbox.get(job_id, "names")),
        drawn=drawn,
    )


async def _diff(sandbox: Sandbox, job_id: str, folder: str, asked: Mapping[str, str]) -> None:
    """One file for each of `asked`, whose values are options."""
    # git ends with 1 when something differs, which is no failure.
    lines = [
        f"{_DIFF} {options} {BEFORE} {AFTER} > {name} || [ $? -eq 1 ]"
        for name, options in asked.items()
    ]
    result = await sandbox.exec(
        job_id,
        ["bash", "-ec", "\n".join(lines)],
        cwd=folder or ".",
        env=_NO_REPOSITORY,
        timeout=_SECONDS,
    )
    if not result.ok:
        raise CouldNotProcess(f"The files could not be compared. {_last_line(result)}".strip())


def _inside(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


async def apply(sandbox: Sandbox, job_id: str, folder: str, patch: str) -> str:
    """Change the files in `folder`. `patch` is the path of a file in the workspace. Returns why
    it does not fit, in git's words, and changes nothing then."""
    up = "../" * len(folder.split("/"))
    result = await sandbox.exec(
        job_id,
        ["git", "apply", "--whitespace=nowarn", f"{up}{patch}"],
        cwd=folder,
        env=_NO_REPOSITORY,
        timeout=_SECONDS,
    )
    return "" if result.ok else _last_line(result) or "git gave no reason."


def _last_line(result: ExecResult) -> str:
    return (result.stderr.strip().splitlines() or [""])[-1][:300]


def _compared(listed: bytes) -> tuple[Compared, ...]:
    """Each has three fields: the numbers of lines, and the path on both sides."""
    fields = listed.decode("utf-8", "replace").split("\0")[:-1]
    found = []
    for numbers, before, after in zip(fields[::3], fields[1::3], fields[2::3], strict=True):
        added, removed, _ = numbers.split("\t")
        status = "added" if before == _NOWHERE else "removed" if after == _NOWHERE else "changed"
        path = (before if after == _NOWHERE else after).split("/", 1)[1]
        found.append(Compared(path, status, _number(added), _number(removed)))
    return tuple(found)


def _number(written: str) -> int:
    return int(written) if written.isdecimal() else 0
