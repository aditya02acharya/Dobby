"""What changed between a file somebody handed over and the copy they get back."""

import re
from collections.abc import Iterator, Sequence
from pathlib import PurePosixPath

from dobby.contract import ChangedFile, ChangedLine
from dobby.sandbox.patches import Compared

MOST_LINES = 5_000  # shown to a person, of all files together
_LONGEST_LINE = 2_000  # characters; a program packed into one line may have millions
LONGEST_PARAGRAPH = 40_000  # which is one line in the words of a document
_NEAR = 3  # lines kept around a change when not all of them fit
_HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_KINDS = {" ": "same", "+": "added", "-": "removed"}

# Read when a project is installed, or by the service that tests it.
_RUNS_BY_ITSELF = re.compile(
    r"(?:^|/)(?:setup\.py|conftest\.py|sitecustomize\.py|usercustomize\.py|build\.rs|binding\.gyp"
    r"|\.gitlab-ci\.yml|\.travis\.yml|azure-pipelines\.yml|Jenkinsfile|\.pre-commit-config\.yaml"
    r"|\.envrc|[^/]+\.pth)$"
    r"|(?:^|/)(?:\.github/(?:workflows|actions)|\.circleci|\.husky|\.githooks)/"
)
_ON_INSTALLATION = re.compile(r'"(?:pre|post)?(?:install|prepare|publish|pack)(?:Only)?"\s*:')


def changed_files(
    files: Sequence[Compared], drawn: bytes, longest: int = _LONGEST_LINE
) -> tuple[list[ChangedFile], bool]:
    """With their lines, and whether some of those were left out."""
    stretches = list(_sections(drawn))
    if len(stretches) != len(files):  # it was too much to fetch
        stretches = [[] for _ in files]
    whole = sum(map(len, stretches)) <= MOST_LINES
    left, shortened = MOST_LINES, False
    made = []
    for file, lines in zip(files, stretches, strict=True):
        shown = lines if whole else _near_changes(lines)
        shortened |= len(shown) > left or (bool(file.added + file.removed) and not lines)
        shortened |= any(len(line.text) > longest for line in shown[:left])
        made.append(
            ChangedFile(
                path=file.path,
                status=file.status,
                added=file.added,
                removed=file.removed,
                lines=[_cut(line, longest) for line in shown[:left]],
                runs_by_itself=_runs_by_itself(file.path, lines),
            )
        )
        left -= len(made[-1].lines)
    return made, shortened


def _sections(drawn: bytes) -> Iterator[list[ChangedLine]]:
    """The lines of each file in what `git diff` wrote. Only a line of git's own begins without a
    space, plus, minus or backslash."""
    lines: list[ChangedLine] | None = None
    before = after = 0
    in_hunk = False
    for raw in drawn.split(b"\n"):
        line = raw.decode("utf-8", "replace")
        if line.startswith("diff --git "):
            if lines is not None:
                yield lines
            lines, in_hunk = [], False
        elif found := _HUNK.match(line):
            before, after, in_hunk = int(found[1]), int(found[2]), True
        elif in_hunk and lines is not None and line[:1] in _KINDS:
            kind = _KINDS[line[0]]
            lines.append(
                ChangedLine(
                    kind=kind,
                    before=None if kind == "added" else before,
                    after=None if kind == "removed" else after,
                    text=line[1:].removesuffix("\r"),
                )
            )
            before += kind != "added"
            after += kind != "removed"
    if lines is not None:
        yield lines


def _cut(line: ChangedLine, longest: int) -> ChangedLine:
    if len(line.text) <= longest:
        return line
    return line.model_copy(update={"text": f"{line.text[:longest]}…"})


def _near_changes(lines: Sequence[ChangedLine]) -> list[ChangedLine]:
    kept = set[int]()
    for index, line in enumerate(lines):
        if line.kind != "same":
            kept |= set(range(index - _NEAR, index + _NEAR + 1))
    return [line for index, line in enumerate(lines) if index in kept]


def _runs_by_itself(path: str, lines: Sequence[ChangedLine]) -> bool:
    if PurePosixPath(path).name == "package.json":
        return any(
            line.kind == "added" and _ON_INSTALLATION.search(line.text) is not None
            for line in lines
        )
    return _RUNS_BY_ITSELF.search(path) is not None
