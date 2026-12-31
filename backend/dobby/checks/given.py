"""What was wrong already in the file that a person gave to be changed.

Nobody who asks for another word on one slide asks about the pale title of the next. So a change is
judged by the faults it adds. Those that were there before are named in the result of the check.
"""

import re
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Sequence

from dobby.contract import Proof

from .context import CheckContext
from .opening import suffix
from .registry import CheckResult, passed
from .words import count

_QUOTED = re.compile(r"“[^”]*”")
_IN_A_CELL = re.compile(r"^(?:'.*?'|\w+)![A-Z]{1,3}\d+")


async def given_data(ctx: CheckContext) -> bytes | None:
    """The file as it was given, if this is a changed copy of the same kind."""
    original = await ctx.bench.changes.original(ctx.deliverable)
    if original is None or suffix(original.name) != suffix(ctx.deliverable.filename):
        return None
    return await ctx.bench.blobs.get(original.sha256)


def added[T](
    problems: Iterable[T], before: Iterable[Hashable], key: Callable[[T], Hashable]
) -> tuple[list[T], list[T]]:
    """Which of the problems are new, and which stood there before."""
    left = Counter(before)
    new, old = [], []
    for problem in problems:
        same = key(problem)
        (old if left[same] > 0 else new).append(problem)
        left[same] -= 1
    return new, old


def added_words(problems: Sequence[str], before: Sequence[str]) -> tuple[list[str], list[str]]:
    """The same for problems in words. A fault is no new one because the word that was changed
    stands in it: a renamed heading, or another price in a cell that held text all along."""
    new, old = added(problems, before, key=str)
    left = (Counter(before) - Counter(old)).elements()
    new, reworded = added(new, map(_without_the_wording, left), key=_without_the_wording)
    return new, [*old, *reworded]


def _without_the_wording(problem: str) -> str:
    cell = _IN_A_CELL.match(problem)
    return cell[0] if cell else _QUOTED.sub("", problem)


def passed_as_given(good: str, old: Sequence[str]) -> CheckResult:
    if not old:
        return passed(good)
    return passed(
        f"The change adds nothing of this kind. {count(len(old), 'place')} in your own file had it "
        "before and stayed as it was.",
        Proof(label="As you gave it", kind="text", content="\n".join(old[:20])),
    )
