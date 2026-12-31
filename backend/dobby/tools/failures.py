"""What a failed run says about a fault: whether it shows what was reported, or only that the test
does not suit the program it was run on."""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from dobby.sandbox.models import ExecResult
from dobby.sources.extraction.needed import package_of
from dobby.sources.traces import Frame, Trace, path_of, traces_in

NO_MODULE = re.compile(
    r"No module named '([\w.-]+)'|Cannot find (?:module|package) '([^'./][^']*)'"
)
_NO_COMMAND = re.compile(r"(?:^|: )(?:line \d+: )?([\w.+-]+): command not found", re.MULTILINE)
_COMMAND_MISSING = 127
_NEVER_BEGAN = re.compile(
    r"can't open file|No such file or directory|file or directory not found|no tests ran"
    r"|fixture '[^']+' not found|unrecognized arguments|Cannot find module '[./]"
)
_NOT_FOUND = re.compile(r"no such file or directory[:,] (?:open )?'([^']+)'", re.IGNORECASE)
_USAGE = re.compile(r"^\s*usage:", re.IGNORECASE | re.MULTILINE)
_ASSERTIONS = frozenset({"AssertionError", "Failed"})
_LONGEST_MESSAGE = 300


@dataclass(frozen=True)
class Failure:
    """`why_not` is empty when it shows a fault of the program."""

    exception: str = ""
    message: str = ""
    path: str = ""
    line: int = 0
    function: str = ""
    own_assertion: bool = False  # the test expected something else, rather than a crash
    needs: str = ""  # a package or program that is not here
    why_not: str = ""

    @property
    def place(self) -> str:
        return f"{self.path}, line {self.line}" if self.path else ""

    def words(self, *, with_file: bool = True) -> str:
        """ "KeyError in rates.py, line 88"."""
        place = self.place if with_file else self.place.removeprefix(f"{self.path}, ")
        name = self.exception or self.message or "a failure"
        return f"{name} in {place}" if place else name


@dataclass(frozen=True)
class Target:
    """What a run was about. All paths are as they are named in the folder where it ran."""

    paths: Collection[str]  # files of the person
    added: Collection[str] = ()  # files of the test
    not_here: Collection[str] = ()  # packages that the program needs and the sandbox lacks
    # It is the one thing to repair, so a trace that names another file is about it all the same:
    # what was pasted has no name of its own.
    alone: bool = False

    @property
    def every_path(self) -> tuple[str, ...]:
        return (*self.paths, *self.added)


def failure_of(result: ExecResult, target: Target, reported: Sequence[Trace]) -> Failure | None:
    """None when the run ended well. Where several things failed, the one that was reported."""
    if result.ok:
        return None
    if result.too_many_processes:
        return Failure(why_not="the sandbox ended it for having too many processes at once")
    printed = f"{result.stdout}\n{result.stderr}"
    traces = traces_in(printed)
    found = [
        _failure(trace, where, target)
        for trace in traces
        if (where := _last_in(trace, target.every_path)) is not None
    ]
    if missing := _missing(result, printed, target, found):
        return missing
    if result.timed_out:
        return Failure(message="no end within the time it was given")
    as_reported = [each for each in found if any(is_same(each, one, target) for one in reported)]
    counting = [each for each in found if not each.why_not]
    if best := next(iter([*as_reported, *counting, *found]), None):
        return best
    if match := _NEVER_BEGAN.search(printed):
        return Failure(why_not=f"the command did not begin: “{match[0]}”")
    return Failure(message=f"exit code {result.exit_code}")


def called_wrongly(
    failure: Failure, command: str, printed: str, given: Collection[str] = ()
) -> str:
    """Why a run says something about the command and not about the program. No repair changes how
    it ends, so taken for the fault it would stand against every repair. `given` are the names of
    the person's other files: a program that misses one of them was only started without it."""
    if failure.own_assertion or failure.why_not:
        return ""
    missing = _NOT_FOUND.search(failure.message)
    if missing and (missing[1] in command or re.split(r"[/\\]+", missing[1])[-1] in given):
        return f"“{missing[1]}” is not where the command runs"
    if not failure.exception and _USAGE.search(printed):
        return "the program only says how it is called"
    return ""


def is_same(failure: Failure, reported: Trace, target: Target) -> bool:
    """The same exception, in the same line or function of the same file."""
    if failure.why_not or failure.own_assertion or failure.exception != reported.exception:
        return False
    where = _last_in(reported, target.paths, alone=target.alone)
    if where is None or where[0] != failure.path:
        return False
    frame = where[1]
    named = frame.function.rpartition(".")[2]
    return frame.line == failure.line or (
        named not in ("", "<module>") and named == failure.function
    )


def reported_in(texts: Sequence[str], target: Target) -> list[Trace]:
    """What the person saw: the traces that lead into these files."""
    found = [trace for text in texts for trace in traces_in(text)]
    return [trace for trace in found if _last_in(trace, target.paths, alone=target.alone)]


def _failure(trace: Trace, where: tuple[str, Frame], target: Target) -> Failure:
    path, frame = where
    message = trace.message[:_LONGEST_MESSAGE]
    in_test = path in target.added
    own = in_test and trace.exception in _ASSERTIONS
    why_not = ""
    if in_test and not own:
        # Something that only the repaired version has, or a mistake in the test.
        why_not = f"the test itself stops with {trace.exception}"
        why_not += f" ({message})" if message else ""
    function = frame.function.rpartition(".")[2]
    return Failure(trace.exception, message, path, frame.line, function, own, why_not=why_not)


def _last_in(
    trace: Trace, paths: Collection[str], *, alone: bool = False
) -> tuple[str, Frame] | None:
    """The innermost call in one of these files."""
    for frame in reversed(trace.own_frames):
        if path := path_of(frame, paths):
            return path, frame
    if alone and len(paths) == 1 and trace.own_frames:
        return next(iter(paths)), trace.own_frames[-1]
    return None


def _missing(
    result: ExecResult, printed: str, target: Target, found: Sequence[Failure]
) -> Failure | None:
    """A package or program that is not here, which says nothing about the fault."""
    needs = ""
    if match := NO_MODULE.search(printed):
        name = (match[1] or match[2]).split(".")[0]
        needs = package_of(name)
        own = {path.split("/")[0].removesuffix(".py") for path in target.every_path}
        in_test = any(each.why_not for each in found)
        if name in own or (in_test and needs.casefold() not in map(str.casefold, target.not_here)):
            return None
    elif result.exit_code == _COMMAND_MISSING and (match := _NO_COMMAND.search(printed)):
        needs = match[1]
    if not needs:
        return None
    return Failure(needs=needs, why_not=f"it needs {needs}, which is not here")
