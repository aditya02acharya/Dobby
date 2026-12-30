"""What the model sees at one step, computed from stored records and nothing else.

    system prompt and tools     the same for the whole job
    the request                 word for word
    the conversation            only grows, until older parts are cleared or summarised
    the state of the job        brief, limits, decisions, corrections, sources … and what is left

Everything before the state stays the same from step to step, so gateways can cache it, and the
agreement with the person is always the last thing the model reads.

When the whole outgrows `CLEAR_AT` of the window, the text of older tool results is replaced by a
pointer that `recall` can reopen. Beyond `SUMMARISE_AT` the builder asks for a summary. It never
returns more than fits, even if nobody follows that advice.
"""

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from dobby.core.tokens import PICTURE_TOKENS, message_tokens, shorten, text_tokens
from dobby.gateway.conversation import OWN_KEY
from dobby.tools.base import Picture

from . import pictures

CLEAR_AT = 0.60
SUMMARISE_AT = 0.85
RECENT_STEPS = 4  # always shown whole, as far as they fit
_PICTURE_STEPS = RECENT_STEPS  # after that a picture is only named, and can be looked at again
_MOST_PICTURES = 8
_PICTURE_SHARE = 0.25  # of the room at most
_CLEAR_IN_STEPS_OF = 8  # clearing one more result at each step would make every cache useless
_WORTH_CLEARING = 120  # tokens
_AGREED_SHARE = 0.6  # of the window at most, for what must be word for word
_FLEXIBLE_SHARE = 0.2  # of the window, for the parts of the state that may be shortened
_REQUEST_SHARE = 0.2
_BACKGROUND_SHARE = 0.1
_MOST_BACKGROUND = 6_000  # tokens; it is sent again with every step
_MARGIN = 0.95  # our token counts are estimates
_LEFT_TOKENS = 60  # for the last line, which can only be written when the rest is measured
_POINTER_TOKENS = 45
_SQUEEZE = (3_000, 1_200, 500, 350, 200, 80, 40)
_WORTH_SUMMARISING = 0.15  # of the room; less than this and it would be done again at each step
_OPAQUE = ("reasoning", "reasoning_content", "reasoning_details")

_PARTS = {  # in the words of a person who has to decide what to do about it
    "instructions": "the instructions and the tools",
    "request": "the request",
    "assignment": "the assignment",
    "brief": "the brief",
    "limits": "the limits",
    "corrections": "what people have said since the work began",
    "decisions": "the decisions and proposals so far",
    "questions": "the questions and their answers",
    "deliverables": "the list of deliverables with their locked passages",
}

Message = dict[str, Any]


class ContextTooSmall(Exception):
    """What must be shown word for word does not fit into this model's window."""

    def __init__(self, needed: int, available: int, largest: str) -> None:
        super().__init__(
            f"What the model must be shown word for word needs {needed:,} tokens, most of them "
            f"for {_PARTS.get(largest, largest)}, and the model has room for {available:,}."
        )
        self.needed = needed
        self.available = available
        self.largest = largest  # the part that takes most: a name of the state, or "instructions"


@dataclass(frozen=True)
class Window:
    tokens: int  # input and output together
    output: int  # kept free for the answer

    @property
    def room(self) -> int:
        return max(0, int(self.tokens * _MARGIN) - self.output)


@dataclass(frozen=True)
class Section:
    """A part of the state. It is shown word for word unless it says where to read the rest."""

    text: str
    reopen: str = ""  # what to pass to `recall`; empty means that it must never be shortened


@dataclass(frozen=True)
class StoredMessage:
    raw: Message
    model: str = ""  # who wrote it
    recall_id: str = ""  # of a tool result: `tool_calls.id`
    label: str = ""  # of a tool result: what was called, for the pointer
    pictures: tuple[Picture, ...] = ()  # of a tool result
    is_summary: bool = False  # it stands for everything before it


@dataclass(frozen=True)
class Records:
    system: str
    tool_tokens: int
    request: str  # the first message
    state: Mapping[str, Section]
    render_state: Callable[[Mapping[str, str]], str]  # a pure function: the prompt `state`
    messages: Sequence[StoredMessage]
    left: str = ""  # money and time
    background: str = ""  # shown after the request: files, and what an earlier run found
    model: str = ""
    sees: bool = False  # whether the model may be sent pictures


@dataclass(frozen=True)
class Context:
    messages: list[Message]
    tokens: int  # estimate of everything that is sent
    used: float  # share of the window
    for_steps: int  # tokens that all steps together may take
    cleared: int = 0  # results replaced by pointers
    left_out: int = 0  # messages that did not fit at all
    summarise: bool = False  # the older messages should be replaced by a summary
    seen: tuple[str, ...] = ()  # `tool_calls.id` of those whose pictures are in it


Group = tuple[StoredMessage, ...]  # one message, or a tool turn with all of its results


@dataclass
class _Draft:
    """The conversation while it is being made to fit."""

    groups: list[Group]
    budget: int  # tokens for all groups
    cleared: int = 0
    size: int = field(init=False)

    def __post_init__(self) -> None:
        self.measure()

    def measure(self) -> None:
        self.size = sum(message_tokens(message.raw) for group in self.groups for message in group)


def build_context(records: Records, window: Window) -> Context:
    room = window.room
    request = shorten(records.request, int(room * _REQUEST_SHARE), _rest_at("request"))
    if records.background:
        most = min(_MOST_BACKGROUND, int(room * _BACKGROUND_SHARE))
        background = shorten(records.background, most, "\n[The rest of it is not shown.]")
        # The mark for somebody else's words may have been cut off with the rest.
        end = "\n</outside>" if _is_open(background) else ""
        request = f"{request}\n\n{background}{end}"
    state = _fit_state(records.state, room)
    fixed = (
        text_tokens(records.system)
        + records.tool_tokens
        + message_tokens(_user(request))
        + message_tokens(_user(records.render_state(state | {"left": records.left})))
        + _LEFT_TOKENS
    )
    if fixed >= room:
        sizes = {name: text_tokens(text) for name, text in state.items()}
        sizes["instructions"] = text_tokens(records.system) + records.tool_tokens
        sizes["request"] = text_tokens(request)
        raise ContextTooSmall(fixed, room, max(sizes, key=lambda name: sizes[name]))

    groups = _groups(_readable(records.messages, records.model))
    draft = _Draft(_with_pictures(groups, records.sees, room), room - fixed)
    if fixed + draft.size > CLEAR_AT * room:
        _clear_old_results(draft, int(CLEAR_AT * room) - fixed)
    summarise = (
        fixed + draft.size > SUMMARISE_AT * room
        and _size_of_older(draft) > _WORTH_SUMMARISING * room
    )
    before = _count(draft.groups)
    if draft.size > draft.budget:
        _squeeze(draft)
    left_out = before - _count(draft.groups)

    tokens = fixed + draft.size
    used = tokens / room
    conversation = (message.raw for group in draft.groups for message in group)
    left = [records.left]  # nothing on the window: it is emptied as it fills and never runs out
    if left_out:
        left.append(f"{left_out} earlier messages did not fit and are not shown")
    state["left"] = "; ".join(filter(None, left))
    messages = _joined([_user(request), *conversation, _user(records.render_state(state))])
    seen = tuple(_seen(draft.groups))
    return Context(messages, tokens, used, draft.budget, draft.cleared, left_out, summarise, seen)


def beginning(result: str, tokens: int, recall_id: str) -> str:
    """A tool result in at most about `tokens`, and where to read the rest of it."""
    if text_tokens(result) <= tokens:
        return result
    kept = shorten(result, tokens - _POINTER_TOKENS)
    # The end of the mark for somebody else's words may have been cut off with the rest.
    end = "\n</outside>" if _is_open(kept) else ""
    where = f"id {recall_id}, start {len(kept)}"
    return f"{kept}{end}\n[Shortened. For the rest call recall with {where}.]"


def _is_open(text: str) -> bool:
    return text.count("<outside from=") > text.count("</outside>")


def recent_start(messages: Sequence[StoredMessage]) -> int:
    """Index of the first message that a summary should leave as it is."""
    groups = _groups(messages)
    return sum(len(group) for group in groups[: max(0, len(groups) - RECENT_STEPS)])


# --- the state of the job -------------------------------------------------------------------------


def _fit_state(state: Mapping[str, Section], room: int) -> dict[str, str]:
    """Everything agreed word for word, and as much of the rest as there is room for."""
    texts = {name: section.text.strip() for name, section in state.items()}
    agreed = {
        name: text_tokens(texts[name]) for name, section in state.items() if not section.reopen
    }
    if sum(agreed.values()) > room * _AGREED_SHARE:
        largest = max(agreed, key=lambda name: agreed[name])
        raise ContextTooSmall(sum(agreed.values()), int(room * _AGREED_SHARE), largest)
    flexible = sorted(
        (name for name, section in state.items() if section.reopen),
        key=lambda name: text_tokens(texts[name]),
    )
    left = int(room * _FLEXIBLE_SHARE)
    for position, name in enumerate(flexible):  # smallest first: what it spares, others can use
        share = left // (len(flexible) - position)
        texts[name] = shorten(texts[name], share, _rest_at(state[name].reopen))
        left -= text_tokens(texts[name])
    return texts


def _rest_at(place: str) -> str:
    return f"\n[Shortened. Call recall with id {place} for the rest.]"


# --- the conversation -----------------------------------------------------------------------------


def _readable(messages: Iterable[StoredMessage], model: str) -> list[StoredMessage]:
    """Opaque reasoning means something only to the model that wrote it."""
    return [
        message
        if message.model in ("", model) or not model
        else replace(
            message, raw={key: value for key, value in message.raw.items() if key not in _OPAQUE}
        )
        for message in messages
    ]


def _groups(messages: Sequence[StoredMessage]) -> list[Group]:
    """A tool turn and its results stay together: a gateway refuses one without the other."""
    groups: list[list[StoredMessage]] = []
    for message in messages:
        if message.raw.get("role") == "tool" and groups:
            groups[-1].append(message)
        else:
            groups.append([message])
    return [tuple(group) for group in groups]


def _with_pictures(groups: Sequence[Group], sees: bool, room: int) -> list[Group]:
    """The newest pictures after the results that brought them, and the others named."""
    left = min(_MOST_PICTURES, int(room * _PICTURE_SHARE) // PICTURE_TOKENS)
    recent = max(0, len(groups) - _PICTURE_STEPS)
    done: list[Group] = []
    for at in range(len(groups) - 1, -1, -1):
        group = groups[at]
        brought = [picture for message in group for picture in message.pictures]
        if brought:
            shown = min(left, len(brought)) if sees and at >= recent else 0
            left -= shown
            group = (*group, StoredMessage(pictures.message(brought, shown, sees=sees)))
        done.append(group)
    return done[::-1]


def _count(groups: Iterable[Group]) -> int:
    return sum(map(len, groups))


def _seen(groups: Iterable[Group]) -> Iterable[str]:
    for group in groups:
        if isinstance(group[-1].raw.get("content"), list):
            yield from (message.recall_id for message in group if message.pictures)


def _clear_old_results(draft: _Draft, target: int) -> None:
    """Replace the oldest bulky texts with pointers until the target is met, a batch at a time."""
    old = range(max(0, len(draft.groups) - RECENT_STEPS))
    bulky = [
        (at, index)
        for at in old
        for index, message in enumerate(draft.groups[at])
        if message_tokens(_cleared(message).raw) + _WORTH_CLEARING < message_tokens(message.raw)
    ]
    for start in range(0, len(bulky), _CLEAR_IN_STEPS_OF):
        if draft.size <= target:
            return
        for at, index in bulky[start : start + _CLEAR_IN_STEPS_OF]:
            group = list(draft.groups[at])
            group[index] = _cleared(group[index])
            draft.groups[at] = tuple(group)
            draft.cleared += 1
        draft.measure()


def _size_of_older(draft: _Draft) -> int:
    """Tokens that a summary would replace."""
    return sum(
        message_tokens(message.raw)
        for group in draft.groups[:-RECENT_STEPS]
        for message in group
        if not message.is_summary
    )


def _cleared(message: StoredMessage) -> StoredMessage:
    if message.raw.get("role") == "tool":
        size = len(_text(message.raw))
        pointer = (
            f"[Cleared to save room: {size:,} characters from {message.label or 'this tool'}. "
            f"Call recall with id {message.recall_id} to read them again.]"
        )
        return replace(message, raw=message.raw | {"content": pointer})
    return replace(message, raw=_with_arguments_cleared(message.raw))


def _with_arguments_cleared(raw: Message) -> Message:
    """Long texts the model wrote as arguments are stored as deliverables or files anyway."""
    if not raw.get("tool_calls"):
        return raw
    calls = []
    for call in raw["tool_calls"]:
        function = call.get("function", {})
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except ValueError:
            arguments = {}
        if isinstance(arguments, dict):
            short = {
                key: f"[{len(value):,} characters, cleared to save room]"
                if isinstance(value, str) and len(value) > 600
                else value
                for key, value in arguments.items()
            }
            if short != arguments:
                call = call | {"function": function | {"arguments": json.dumps(short)}}
        calls.append(call)
    if calls == raw["tool_calls"]:
        return raw
    return _own_words(raw) | {"tool_calls": calls}


def _own_words(raw: Message) -> Message:
    """Without the copy as the Responses API wrote it. The gateway makes a new one from ours."""
    return {key: value for key, value in raw.items() if key != OWN_KEY}


def _squeeze(draft: _Draft) -> None:
    """The last resort: only name the pictures, then shorten or leave out what was seen before.

    What is new comes last. A file that was just opened counts as read, and the findings of the
    checks say what to do now, so neither may be cut while there is anything older."""
    groups = [
        tuple(replace(message, raw=pictures.without(message.raw)) for message in group)
        for group in draft.groups
    ]
    news = max((at for at, group in enumerate(groups) if _is_turn(group)), default=0)
    draft.groups = groups
    draft.measure()
    for fewer in _smaller(groups[:news], groups[news:]):
        if draft.size <= draft.budget:
            return
        draft.groups = fewer
        draft.measure()
    while draft.groups and draft.size > draft.budget:
        draft.groups.pop(0)
        draft.measure()


def _smaller(earlier: list[Group], new: list[Group]) -> Iterable[list[Group]]:
    """The same conversation in less and less room."""
    summary = [group for group in earlier if group[0].is_summary]
    steps = [group for group in earlier if not group[0].is_summary]
    for limit in _SQUEEZE:
        steps = _all_shortened(steps, limit)
        yield [*summary, *steps, *new]
    if new and _is_turn(new[0]):
        said, *results = new[0]
        new = [(_shortened(said, _SQUEEZE[-1]), *results), *new[1:]]
        yield [*summary, *steps, *new]
    while steps:
        steps = steps[max(1, len(steps) // 8) :]  # each try counts everything again
        yield [*summary, *steps, *new]
    for limit in _SQUEEZE:
        yield [*_all_shortened(summary, limit), *new]
    for limit in _SQUEEZE:  # what is new does not even fit alone
        yield _all_shortened([*summary, *new], limit)


def _all_shortened(groups: Iterable[Group], limit: int) -> list[Group]:
    return [tuple(_shortened(message, limit) for message in group) for group in groups]


def _is_turn(group: Group) -> bool:
    return group[0].raw.get("role") == "assistant"


def _shortened(message: StoredMessage, limit: int) -> StoredMessage:
    if message.is_summary:
        limit *= 3  # it stands for many steps
    if message.raw.get("role") != "tool":
        cleared = _with_arguments_cleared(message.raw)
        text = _text(cleared)
        if text_tokens(text) > limit:
            cleared = _own_words(cleared) | {"content": shorten(text, limit, " [shortened]")}
        return replace(message, raw=cleared)
    text = _text(message.raw)
    if limit <= _POINTER_TOKENS < text_tokens(text):
        return _cleared(message)  # nothing of it would be left, and this says what it was
    return replace(
        message, raw=message.raw | {"content": beginning(text, limit, message.recall_id)}
    )


# --- messages -------------------------------------------------------------------------------------


def _joined(messages: Iterable[Message]) -> list[Message]:
    """Some models refuse two user messages in a row, so make them one."""
    joined: list[Message] = []
    for message in messages:
        if joined and message["role"] == joined[-1]["role"] == "user":
            joined[-1] = {"role": "user", "content": _both(joined[-1], message)}
        else:
            joined.append(message)
    return joined


def _both(first: Message, second: Message) -> str | list[dict[str, Any]]:
    one, other = first["content"], second["content"]
    if isinstance(one, str) and isinstance(other, str):
        return f"{one}\n\n{other}"
    parts = [[{"type": "text", "text": c}] if isinstance(c, str) else c for c in (one, other)]
    return [*parts[0], *parts[1]]


def _user(text: str) -> Message:
    return {"role": "user", "content": text}


def _text(raw: Message) -> str:
    content = raw.get("content")
    return content if isinstance(content, str) else ""
