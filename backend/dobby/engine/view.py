"""What a model is sent at one step. Pure functions over what is stored.

    instructions and tools       the same until a cut
    opening                      the request and what the agent starts from; stored with the cut
    last steps before the cut    their results shortened if they have to be
    everything since             only added to

Between two cuts nothing that was sent changes, byte for byte. So gateways can cache it, and a
provider that ties a model's thinking to what stood before it takes that thinking back.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from dobby.contract import ModelInfo, StrandRole
from dobby.core.tokens import message_tokens, shorten, text_tokens
from dobby.gateway.conversation import PRIVATE, without_thoughts
from dobby.store.tables import MessageKind

from . import pictures
from .kit import UNKNOWN_WINDOW

USUAL_WORKING = 200_000  # tokens; more can be read, and costs more at every step
WIDE = 64_000  # tokens; from here on there is room to note findings and to say things again
_MARGIN = 0.95  # our token counts are estimates
_OUTPUT = 16_000  # tokens; enough for a long chapter in one call
_OUTPUT_SHARE = 0.25  # of the window at most
_RESULT_SHARE = 0.25  # of what is filled, for one result; the rest is behind `recall`
_SMALLEST_RESULT = 1_500  # tokens
_POINTER_TOKENS = 45
LEAST_RESULT = 100  # tokens
_LONG_ARGUMENT = 600  # characters
_SHORTENED = " [shortened]"
_OF_ITS_TIME = (  # what an opening says anew, and says better
    MessageKind.OPENING, MessageKind.LINE, MessageKind.BINDING, MessageKind.WORD,
)  # fmt: skip

type Message = dict[str, Any]


class ContextTooSmall(Exception):
    """What must be shown word for word leaves no room to work. `said` is the share of the room
    that people's words take; 0 when the instructions and tools alone are too much."""

    def __init__(self, said: float) -> None:
        super().__init__(f"What must be shown does not fit; people's words take {said:.0%}.")
        self.said = said


@dataclass(frozen=True)
class Window:
    tokens: int  # input and output together
    output: int  # kept free for the answer

    @property
    def room(self) -> int:
        return max(0, int(self.tokens * _MARGIN) - self.output)


@dataclass(frozen=True)
class Stored:
    raw: Message
    kind: MessageKind
    position: int
    tokens: int
    step: int = 0
    model: str = ""  # who wrote it
    ref: str = ""  # of a tool result: "r417"
    source: str = ""  # of a tool result: "source 7", if it showed one

    @property
    def is_turn(self) -> bool:
        return self.raw["role"] == "assistant"

    @property
    def is_result(self) -> bool:
        return self.raw["role"] == "tool"


@dataclass(frozen=True)
class Context:
    messages: list[Message]
    tokens: int  # estimate of everything that is sent
    for_steps: int  # tokens that everything after the opening may take
    new: Sequence[Stored]  # what the agent has not answered yet, as it is sent


def window_of(model: ModelInfo) -> Window:
    tokens = model.context_tokens or UNKNOWN_WINDOW
    output = min(model.max_output_tokens or _OUTPUT, _OUTPUT, int(tokens * _OUTPUT_SHARE))
    return Window(tokens, output)


def working_size(model: ModelInfo, role: StrandRole, dearer_from: int | None = None) -> int:
    """Tokens of the window that are filled. From `dearer_from` on the model costs more."""
    window = model.context_tokens or UNKNOWN_WINDOW
    usual = min(window, USUAL_WORKING, dearer_from or USUAL_WORKING)
    size = min(window, model.working_tokens or usual)
    return size if role == StrandRole.LEAD else min(size, max(size // 2, UNKNOWN_WINDOW))


def most_of_one(working: int) -> int:
    """Tokens of one result at most."""
    return max(_SMALLEST_RESULT, int(working * _RESULT_SHARE))


def common_limit(sizes: Sequence[int], room: int) -> int:
    """The tokens at which all of these results fit: what short ones spare, long ones get."""
    for position, size in enumerate(sorted(sizes)):
        limit = room // (len(sizes) - position)
        if size > limit:
            return max(LEAST_RESULT, limit)
        room -= size
    return max(sizes, default=0) + max(room, LEAST_RESULT)


def build(
    fixed: int,
    opening: Stored,
    messages: Sequence[Stored],
    window: Window,
    *,
    result_limit: int,
    model: str,
    sees: bool = True,
) -> Context:
    """`fixed`: tokens of the instructions and tools. `messages`: those from the cut's `tail_from`
    on, without the opening."""
    before = [each for each in messages if each.position < opening.position]
    since = [_readable(each, model) for each in messages if each.position > opening.position]
    shown = [*tail(before, result_limit, sees=sees), *since]
    begins = fixed + opening.tokens
    tokens = begins + sum(each.tokens for each in shown)
    if tokens > window.room:
        raise ContextTooSmall(0)
    raws = joined([opening.raw, *(each.raw for each in shown)])
    return Context(raws, tokens, window.room - begins, unanswered(shown))


def unanswered(messages: Sequence[Stored]) -> list[Stored]:
    """The last turn's results and whatever was said after it."""
    last = max((at for at, each in enumerate(messages) if each.is_turn), default=-1)
    return list(messages[last + 1 :])


# --- before a cut -------------------------------------------------------------------------------


def tail(messages: Iterable[Stored], limit: int, *, sees: bool = True) -> list[Stored]:
    """Steps before a cut as they are shown after it. `limit` is tokens for one result or for what
    the agent said with its calls, or for one piece of news where no step is left. `sees`: whether
    the model can be sent pictures."""
    kept = [each for each in messages if each.kind not in _OF_ITS_TIME]
    if not any(each.is_turn for each in kept):
        return [_cut_short(each, limit) for each in kept if each.kind != MessageKind.RESULT]
    last = max(at for at, each in enumerate(kept) if each.is_turn)
    return [
        _of_a_step(each, limit, stays=sees and at >= last, sees=sees)
        for at, each in enumerate(kept)
    ]


def _of_a_step(message: Stored, limit: int, *, stays: bool, sees: bool) -> Stored:
    if message.is_result:
        return _cut_short(message, limit)
    if message.is_turn:
        return _own_words(message, limit)
    return message if stays else _counted(message, pictures.named(message.raw, sees=sees))


def _cut_short(message: Stored, limit: int) -> Stored:
    text = message.raw["content"]
    if not isinstance(text, str):
        return message
    if message.is_result:
        return _counted(message, message.raw | {"content": beginning(text, limit, message.ref)})
    return _counted(message, message.raw | {"content": shorten(text, limit, _SHORTENED)})


def beginning(result: str, tokens: int, ref: str) -> str:
    """A result in at most about `tokens`, and where to read the rest of it."""
    if text_tokens(result) <= tokens:
        return result
    kept = shorten(result, tokens - _POINTER_TOKENS)
    # The end of the mark for somebody else's words may have been cut off with the rest.
    end = "\n</outside>" if is_open(kept) else ""
    return f"{kept}{end}\n[Shortened. For the rest call recall with id {ref}, start {len(kept)}.]"


def is_open(text: str) -> bool:
    return text.count("<outside from=") > text.count("</outside>")


def _own_words(message: Stored, limit: int) -> Stored:
    """A turn without its thinking, which only counts together with all that stood before it, and
    without the long texts it wrote as arguments, which are stored as files anyway."""
    raw = without_thoughts(message.raw)
    if isinstance(text := raw.get("content"), str):
        raw["content"] = shorten(text, limit, _SHORTENED)
    if raw.get("tool_calls"):
        raw["tool_calls"] = [_with_short_arguments(call) for call in raw["tool_calls"]]
    return _counted(message, raw)


def _with_short_arguments(call: Mapping[str, Any]) -> Mapping[str, Any]:
    function = call.get("function", {})
    try:
        arguments = json.loads(function.get("arguments") or "{}")
    except ValueError:
        arguments = {}
    if not isinstance(arguments, dict):
        return call
    short = {
        key: f"[{len(value):,} characters]"
        if isinstance(value, str) and len(value) > _LONG_ARGUMENT
        else value
        for key, value in arguments.items()
    }
    if short == arguments:
        return call
    return {**call, "function": function | {"arguments": json.dumps(short, ensure_ascii=False)}}


# --- messages -------------------------------------------------------------------------------------


def _readable(message: Stored, model: str) -> Stored:
    """Opaque reasoning means something only to the model that wrote it."""
    if not message.is_turn or message.model in ("", model):
        return message
    raw = {key: value for key, value in message.raw.items() if key not in PRIVATE}
    return _counted(message, raw)


def _counted(message: Stored, raw: Message) -> Stored:
    return message if raw == message.raw else replace(message, raw=raw, tokens=message_tokens(raw))


def joined(messages: Iterable[Message]) -> list[Message]:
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
