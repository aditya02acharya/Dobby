"""Planning a cut: what an agent starts from, and which of its last steps stay. Pure functions over
stored token counts, quick enough only for a thread of their own.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dobby.core.tokens import text_tokens
from dobby.store.tables import MessageKind

from .agreement import STEPS, WORK, Part, share
from .opening import Render, opening_text, opening_tokens, shared, squeezed, without_repeats
from .stand_of_work import Known
from .trail import Call, out_of_view, trail
from .view import (
    LEAST_RESULT,
    WIDE,
    ContextTooSmall,
    Stored,
    common_limit,
    most_of_one,
    tail,
    unanswered,
)

FULL = 0.80  # of what is filled; from here on the view is cut
_DOWN_TO = 0.35
_MORE_STEPS = 0.10, 0.25  # for older steps where the rest takes more than that; and in a small view
_READING = 0.60  # of the window, so that one step can read a whole document
_OF_THE_REST = 0.75  # the same where what binds the agent takes most of a small window
_MOST_STEPS = 4
_KNOWN_SHARE = 0.20  # for what does not bind: how the work stands, and what happened before
_TRAIL_SHARE = 0.35  # of that
_TRAIL_HEADING = 45  # tokens
_BINDING_SHARE = 0.60  # of the room at most
_MUCH_SAID = 0.20  # of the room; with less it is the instructions and tools that take it
_LEAST_ROOM = 1_500  # tokens for results; a tenth of the room in a window that small


@dataclass(frozen=True)
class Sizes:
    """Tokens."""

    fixed: int  # of the instructions and the tools
    room: int
    working: int
    window: int

    @property
    def full(self) -> int:
        return min(self.room, self.working)


@dataclass(frozen=True)
class Ground:
    """What a cut is planned from."""

    binding: Sequence[Part]
    kept: Sequence[Part]  # by the lead, whole, the oldest first
    asked: Sequence[str]  # what the lead had asked to keep
    found: Sequence[Part]  # what has to be written down now, shortened if it must be
    known: Sequence[Known]
    calls: Sequence[Call]
    earlier_calls: int  # that are not among them
    messages: Sequence[Stored]  # that were in view, without the opening
    said: Mapping[str, str]  # other inputs of the prompt `opening`
    let_go: frozenset[str]
    fresh: bool
    sees: bool


@dataclass(frozen=True)
class CutPlan:
    text: str  # of the opening
    tail_from: int
    result_limit: int
    tokens: int
    parts: list[Part]


def plan(ground: Ground, sizes: Sizes, render: Render) -> CutPlan:
    steps = [] if ground.fresh else _steps(ground.messages)
    newest = steps[-1] if steps else _last_news(ground.messages)
    bare = sizes.fixed + opening_tokens(opening_text(ground.binding, ground.said, render))
    left = sizes.room - bare
    bound = sum(part.tokens for part in ground.binding)
    least = min(_LEAST_ROOM, sizes.room // 10)
    if bound > sizes.room * _BINDING_SHARE or left < least:
        much = share(ground.binding, sizes.room)
        raise ContextTooSmall(much if much >= _MUCH_SAID else 0)

    kept = _that_fit(ground.kept, left - least)
    gone = [ref for ref in ground.asked if ref not in {part.ref for part in kept}]
    said = {**ground.said, "dropped": ", ".join(gone)}
    left -= sum(part.tokens for part in kept)
    found = squeezed(ground.found, left - least)
    left -= sum(part.tokens for part in found)
    known = without_repeats(ground.known, newest)
    gaps = sum(each.tokens for each in known if each.section == "gaps")
    # What binds may take much of a small window. Then the steps to come need the rest more.
    for_known = max(min(int(sizes.full * _KNOWN_SHARE), left // 3), min(gaps, left // 2))
    must = [*ground.binding, *kept, *found]
    most = max(min(gaps, for_known), int(for_known * (1 - _TRAIL_SHARE)))
    parts = shared(known, most)
    for_trail = 0 if found else for_known - sum(part.tokens for part in parts)
    text = opening_text([*must, *parts], said, render)
    opening = sizes.fixed + opening_tokens(text) + for_trail

    usual = max(int(sizes.full * FULL), int(sizes.window * _READING))
    most = min(sizes.room, max(usual, opening + int((sizes.room - opening) * _OF_THE_REST)))
    limit, taken = _fit(newest, most_of_one(sizes.working), most - opening, sees=ground.sees)
    if steps and taken and taken[0].is_turn:
        taken = _with_older(ground, steps, taken, limit, opening, sizes)
    shown = [each.ref for each in taken if each.is_result]
    if for_trail > _TRAIL_HEADING:
        calls = out_of_view(ground.calls, shown)
        done = trail(calls, for_trail - _TRAIL_HEADING, ground.earlier_calls)
        parts += [Part("trail", done, "trail", "what you did", group=WORK)] if done else []
    text = opening_text([*must, *parts], said, render)
    after = ground.messages[-1].position + 1 if ground.messages else 1
    return CutPlan(
        text=text,
        tail_from=taken[0].position if taken else after,
        result_limit=limit,
        tokens=sizes.fixed + opening_tokens(text) + sum(each.tokens for each in taken),
        parts=[*must, *parts, *_as_parts(taken, ground.calls)],
    )


def _that_fit(kept: Sequence[Part], tokens: int) -> list[Part]:
    """The newest, as they are never shortened."""
    fit: list[Part] = []
    for part in reversed(kept):
        if part.tokens <= tokens:
            tokens -= part.tokens
            fit.insert(0, part)
    return fit


# --- the steps before it ------------------------------------------------------------------------


def _steps(messages: Sequence[Stored]) -> list[list[Stored]]:
    """Each turn with its results and what was said before the next one."""
    steps: list[list[Stored]] = []
    for each in messages:
        if each.is_turn:
            steps.append([])
        if steps:
            steps[-1].append(each)
    return steps


def _last_news(messages: Sequence[Stored]) -> list[Stored]:
    return [each for each in unanswered(messages) if each.kind != MessageKind.RESULT]


def _fit(newest: Sequence[Stored], most: int, room: int, *, sees: bool) -> tuple[int, list[Stored]]:
    """What the agent has not answered yet, and the tokens to which each result in it is cut."""
    shown = tail(newest, most, sees=sees)
    long = [size for each in shown if (size := _can_give_way(each))]
    limit = min(most, common_limit(long, room - sum(each.tokens for each in shown) + sum(long)))
    shown = tail(newest, limit, sees=sees)
    # A result that was cut can come out a little longer than its limit.
    while (over := sum(each.tokens for each in shown) - room) > 0 and limit > LEAST_RESULT:
        limit = max(LEAST_RESULT, int(limit * 0.95))
        shown = tail(newest, limit, sees=sees)
    if over <= 0:
        return limit, shown
    news = _last_news(newest)
    limit = max(LEAST_RESULT, room // max(1, len(news)))
    return limit, tail(news, limit, sees=sees)


def _can_give_way(message: Stored) -> int:
    """Tokens of a result, or of what the agent said with its calls."""
    if message.is_result:
        return message.tokens
    return text_tokens(message.raw.get("content") or "") if message.is_turn else 0


def _with_older(
    ground: Ground,
    steps: Sequence[Sequence[Stored]],
    taken: list[Stored],
    limit: int,
    opening: int,
    sizes: Sizes,
) -> list[Stored]:
    """A few steps more, as far as the view stays small."""
    used = opening + sum(each.tokens for each in taken)
    more = sizes.full * _MORE_STEPS[sizes.working < WIDE]
    room = min(sizes.room, max(sizes.full * _DOWN_TO, used + more))
    for step in steps[-2 : -_MOST_STEPS - 1 : -1]:
        if ground.let_go & names_in(step):
            break
        messages = [each for each in ground.messages if each.position >= step[0].position]
        longer = tail(messages, limit, sees=ground.sees)
        if opening + sum(each.tokens for each in longer) > room:
            break
        taken = longer
    return taken


def names_in(messages: Sequence[Stored]) -> set[str]:
    """What the lead can let go of by name."""
    return {name for each in messages for name in (each.ref, each.source) if name}


def _as_parts(shown: Sequence[Stored], calls: Sequence[Call]) -> list[Part]:
    about = {f"r{call.number}": f"{call.tool} {call.about}".strip() for call in calls}
    return [
        Part("steps", str(each.raw["content"]), each.ref, about.get(each.ref, ""), group=STEPS)
        for each in shown
        if each.is_result
    ]
