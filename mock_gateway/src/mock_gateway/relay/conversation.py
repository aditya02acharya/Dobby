"""Work out what is new in a request compared with the previous turn of its conversation."""

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Literal

from ..request import Message, ModelRequest, ToolCall
from .store import Closed

RECENT = 50  # finished requests worth comparing with


@dataclass(frozen=True)
class Change:
    """One message, seen from the previous turn."""

    kind: Literal["same", "new", "edited", "yours"]
    position: int  # in the new request, from 1
    message: Message
    before: Message | None = None


def previous_turn(request: ModelRequest, history: list[Closed]) -> Closed | None:
    """The answered request this one continues.

    Clients rebuild their context every turn (budgets, notes, the inbox), so a shared prefix is
    not a reliable sign. Shared messages and our own answer coming back are.
    """
    best: Closed | None = None
    best_score = 0
    for closed in history:
        if closed.answer is None:
            continue
        score = _score(request, closed)
        if score and score >= best_score:  # the latest wins a tie
            best, best_score = closed, score
    return best


def compare(request: ModelRequest, previous: Closed) -> list[Change]:
    old = _conversation(previous.pending.request)
    new = _conversation(request)
    changes: list[Change] = []
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    for tag, old_from, old_to, new_from, new_to in matcher.get_opcodes():
        replaced = old[old_from:old_to] if tag == "replace" else []
        for offset, message in enumerate(new[new_from:new_to]):
            position = new_from + offset + 1
            before = replaced[offset] if offset < len(replaced) else None
            if tag == "equal":
                changes.append(Change("same", position, message))
            elif _is_our_answer(message, previous):
                changes.append(Change("yours", position, message))
            elif before and before.role == message.role and before.call_id == message.call_id:
                changes.append(Change("edited", position, message, before))
            else:
                changes.append(Change("new", position, message))
    return changes


def _conversation(request: ModelRequest) -> list[Message]:
    return [message for message in request.messages if message.role != "system"]


def _score(request: ModelRequest, closed: Closed) -> int:
    old = closed.pending.request
    if request.session_id and old.session_id and request.session_id != old.session_id:
        return 0
    messages = _conversation(request)
    shared = (Counter(messages) & Counter(_conversation(old))).total()
    came_back = any(_is_our_answer(message, closed) for message in messages)
    return shared * 2 + came_back * 3


def _is_our_answer(message: Message, closed: Closed) -> bool:
    answer = closed.answer
    if answer is None or message.role != "assistant":
        return False
    if answer.tool_calls:
        return _content(message.tool_calls) == _content(answer.tool_calls)
    return bool(answer.text) and message.text == answer.text


def _content(calls: tuple[ToolCall, ...]) -> list[tuple[str, dict[str, Any]]]:
    """Without ids, which are assigned after the answer was written, and however JSON is spaced."""
    return [(call.name, call.parsed) for call in calls]
