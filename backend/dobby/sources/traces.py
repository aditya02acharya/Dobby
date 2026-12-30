"""Finding in a text where a program stopped, and with what: a Python traceback, what pytest makes
of one, or the stack of Node.js. The text may be what a program printed or what a person pasted."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import PurePosixPath

_NAME = r"(?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*"
_FILE = re.compile(r'File "(?P<file>[^"\n]+)", line (?P<line>\d+)(?:, in (?P<function>\S+))?')
_ENDED = re.compile(rf"(?P<name>{_NAME})(?: \[\w+\])?(?::\s?(?P<message>.*))?$")
_KNOWN = re.compile(r"(?:Error|Exception|Interrupt|Exit|Warning|Iteration|Group)$")
_QUOTED = re.compile(r"^(?:\s*[>|])+ ?")  # in a mail, or in a group of exceptions
# pytest: "rates.py:88: KeyError", "rates.py:88: in rate" or "test_rates.py:5: "
_PLACE = re.compile(
    r"(?P<file>[^\s:][^:\n]*\.\w+):(?P<line>\d+):(?: in (?P<function>\S+)| (?P<name>\S+))?\s*$"
)
_SAID = re.compile(rf"E\s+(?:(?P<name>{_NAME})(?::\s?(?P<message>.*))?|(?P<words>.*))$")
_RULE = re.compile(r"(?:_{3,}|={3,}|-{3,}|(?:_ ){3,}).*")
_STACK = re.compile(
    r"\s+at (?:(?P<function>[^\s(][^(]*?) \()?(?:file://)?(?P<file>[^\s()]+):(?P<line>\d+):\d+\)?$"
)
_LIBRARIES = re.compile(
    r"^<|^node:|(?:^|[/\\])(?:site-packages|dist-packages|node_modules|python\d[\d.]*)[/\\]"
    r"|[/\\]Python\d+[/\\]Lib[/\\]"
)


@dataclass(frozen=True)
class Frame:
    file: str
    line: int
    function: str = ""

    @property
    def is_library(self) -> bool:
        return _LIBRARIES.search(self.file) is not None


@dataclass(frozen=True)
class Trace:
    exception: str  # without its module: "KeyError"
    message: str
    frames: tuple[Frame, ...]  # the outermost call first

    @property
    def own_frames(self) -> tuple[Frame, ...]:
        """Without those of Python, Node.js and installed packages."""
        return tuple(frame for frame in self.frames if not frame.is_library)


def traces_in(text: str) -> list[Trace]:
    """In the order in which they stand there."""
    lines = text.replace("\r\n", "\n").split("\n")
    return [*_of_python(lines), *_of_pytest(lines), *_of_node(lines)]


def _of_python(lines: list[str]) -> Iterator[Trace]:
    frames: list[Frame] = []
    margin = 0
    for raw in lines:
        line = _QUOTED.sub("", raw)
        words = line.strip()
        if found := _FILE.match(words):
            margin = len(line) - len(line.lstrip())
            frames.append(_frame(found))
            continue
        if not frames or not words:
            continue
        if words.startswith("Traceback (most recent call last)"):
            frames = []
            continue
        ended = _ENDED.match(words)
        # A line of code stands further in than its file, unless a chat has taken the margins away.
        is_outside = len(line) - len(line.lstrip()) < margin
        if ended and (is_outside or (margin == 0 and _KNOWN.search(ended["name"]))):
            yield _trace(ended["name"], ended["message"], frames)
            frames = []


def _of_pytest(lines: list[str]) -> Iterator[Trace]:
    frames: list[Frame] = []
    name = message = ""

    def made() -> Iterator[Trace]:
        if name and frames:
            yield _trace(name, message, frames)

    for before, line in pairwise(["", *lines]):
        if _RULE.fullmatch(line):
            if line.startswith("_ _"):
                continue  # between two calls of the same failure
            yield from made()
            frames, name, message = [], "", ""
        elif found := _PLACE.fullmatch(line):
            frames.append(_frame(found))
            named = found["name"] or ""
            if named and _KNOWN.search(named) and not name.endswith(named):
                name = named
        elif (found := _SAID.fullmatch(line)) and not before.startswith("E "):
            is_named = bool(found["name"]) and (
                found["message"] is not None or _KNOWN.search(found["name"]) is not None
            )
            if is_named:
                name, message = found["name"], found["message"] or ""
            else:  # "E   assert 1 == 2"
                name, message = "AssertionError", line[1:].strip()
    yield from made()


def _of_node(lines: list[str]) -> Iterator[Trace]:
    ended: re.Match[str] | None = None
    frames: list[Frame] = []
    for line in [*lines, ""]:
        if ended and (found := _STACK.match(line)):
            frames.insert(0, _frame(found))
            continue
        if ended and frames:
            yield _trace(ended["name"], ended["message"], frames)
        frames = []
        ended = _ENDED.match(line.strip()) or (ended if line.strip() else None)


def _frame(found: re.Match[str]) -> Frame:
    return Frame(found["file"], int(found["line"]), found["function"] or "")


def _trace(name: str, message: str | None, frames: Iterable[Frame]) -> Trace:
    return Trace(name.rpartition(".")[2], (message or "").strip(), tuple(frames))


def path_of(frame: Frame, paths: Iterable[str]) -> str | None:
    """Which of these files it is in. A trace names it as it lay on somebody's computer, so the
    longest common end of the two paths decides."""
    parts = PurePosixPath(frame.file.replace("\\", "/")).parts
    best, longest = None, 0
    for path in paths:
        other = PurePosixPath(path).parts
        common = 0
        for one, two in zip(reversed(parts), reversed(other), strict=False):
            if one != two:
                break
            common += 1
        if common > longest:
            best, longest = path, common
    return best
