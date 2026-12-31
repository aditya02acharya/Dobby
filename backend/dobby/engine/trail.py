"""What an agent did in steps that it does not see any more, one line for each call. By code, so it
is always there and never wrong. Every line has the number that opens the whole result.
"""

from collections.abc import Iterable, Sequence
from typing import NamedTuple

from dobby.core.tokens import text_tokens
from dobby.store.tables import ToolCallState
from dobby.tools.base import in_one_line

from .stall import SAYS_ONLY_DONE

_PROGRAMS = ("run_code", "reproduce")
_WENT_WRONG = (ToolCallState.FAILED, ToolCallState.UNKNOWN)
_LONGEST = 160  # characters of an error
_FAILED_SHARE = 0.4  # of the room, before anything else


class Call(NamedTuple):
    number: int
    step: int
    tool: str
    about: str
    state: ToolCallState
    error: str
    size: int  # characters of what it brought


def trail(calls: Sequence[Call], most_tokens: int, earlier: int = 0) -> str:
    """`calls` oldest first, and how many came `earlier` than those. Failures come first, with their
    reason, then programs, then the rest. Where there is no room for all, the newest stay."""
    calls = [each for each in calls if each.tool not in SAYS_ONLY_DONE]
    failed = [each for each in calls if each.state in _WENT_WRONG]
    programs = [each for each in calls if each.tool in _PROGRAMS and each.state not in _WENT_WRONG]
    done = {each.number for each in (*failed, *programs)}
    rest = [each for each in calls if each.number not in done]
    lines: list[str] = []
    left = most_tokens
    for group, share in ((failed, _FAILED_SHARE), (programs, 0.5), (rest, 1.0)):
        fitting = _newest(group, int(left * share))
        left -= sum(text_tokens(line) + 1 for line in fitting)
        lines += fitting
    if hidden := earlier + len(calls) - len(lines):
        lines.append(f"- and {hidden} more, which recall finds by words")
    return "\n".join(lines)


def _newest(calls: Sequence[Call], tokens: int) -> list[str]:
    """As many as fit, oldest first."""
    kept: list[str] = []
    for call in reversed(calls):
        line = _line(call)
        tokens -= text_tokens(line) + 1
        if tokens < 0:
            break
        kept.append(line)
    return kept[::-1]


def _line(call: Call) -> str:
    about = f" “{call.about}”" if call.about else ""
    if call.state in _WENT_WRONG:
        why = in_one_line(call.error, _LONGEST) or call.state.value
        return f"- r{call.number} {call.tool}{about} failed: {why}"
    return f"- r{call.number} {call.tool}{about}, {call.size:,} characters"


def out_of_view(calls: Iterable[Call], shown: Iterable[str]) -> list[Call]:
    """Those whose results are not among `shown`, such as "r417"."""
    in_view = set(shown)
    return [each for each in calls if f"r{each.number}" not in in_view]
