"""Running the tool calls of one turn, so that a crash or an interruption at any point is safe.

    pending → running → done | failed        in the normal case
    running, without an effect → run again   after a crash or a pause
    running, with an effect outside → the ledger of actions knows; run again when it has no record
    running, with an effect here → unknown   nobody saw how it ended, and the agent has to look

The results go into the conversation together, when the last call of the turn has ended.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Verb
from dobby.core.canonical import fingerprint
from dobby.core.errors import DobbyError
from dobby.core.tokens import text_tokens
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import MessageKind, StrandRow, ToolCallRow, ToolCallState
from dobby.tools.base import Tool, ToolContext, ToolResult, in_one_line, outside, record_id
from dobby.tools.finishing import Submit
from dobby.tools.toolbox import Toolbox

from .kit import DatabaseGone, Hold, Suspended
from .lease import LeaseLost
from .log import OPEN_CALLS, add_message, answer_calls, open_calls
from .pictures import message, of_call, stored
from .view import beginning, common_limit, most_of_one

log = logging.getLogger(__name__)

_IN_THE_WORKSPACE = (Verb.INSPECT, Verb.DRAFT)  # every other verb goes through the ledger
_SIDE_BY_SIDE = 6
_ROOM_SHARE = 0.75  # of what the next question can take, for the results of one turn
_WORTH_A_NUMBER = 200  # characters; a shorter result is as good as its line in the trail
_LONGEST_ABOUT = 80  # characters

INTERRUPTED = (
    "This was interrupted, and nobody saw how it ended. It may have happened in part or in full. "
    "Look at the present state, for example with list_files, before you do it again."
)
_NOT_HANDED_IN = (
    "Not handed in, because another call of this turn failed. Read its result, deal with it, and "
    "submit again."
)


@dataclass(frozen=True)
class Turn:
    """One agent and what it may use."""

    strand: StrandRow
    step: int
    box: Toolbox
    ctx: ToolContext


@dataclass(frozen=True)
class Room:
    """For what comes after an opening, in tokens."""

    left: int  # in the next question
    working: int  # what is filled of the window


async def run_calls(
    hold: Hold, turn: Turn, calls: Sequence[ToolCallRow], room: Room
) -> list[ToolCallRow]:
    """Bring every call to an end and add the results to the conversation."""
    todo = [call for call in calls if call.state in OPEN_CALLS]
    if all(_only_looks(turn.box, call) for call in todo):
        places = asyncio.Semaphore(_SIDE_BY_SIDE)

        async def one(call: ToolCallRow) -> None:
            async with places:
                await _run(hold, turn, call)

        try:
            async with asyncio.TaskGroup() as tasks:
                for call in todo:
                    tasks.create_task(one(call))
        except ExceptionGroup as group:  # a tool's own failure never gets here
            raise group.exceptions[0] from group
    else:
        for call in sorted(todo, key=lambda call: call.tool == Submit.name):
            if call.tool == Submit.name and any(o.state == ToolCallState.FAILED for o in calls):
                result = ToolResult(_NOT_HANDED_IN, failed=True)
                await _finish(hold, call, ToolCallState.FAILED, result)
            else:
                await _run(hold, turn, call)
    await _answer(hold, turn, calls, room)
    return list(calls)


async def abandon(
    session: AsyncSession, strand: StrandRow, why: str, *, step: int, at: datetime
) -> None:
    """End the calls that will not be run, or not be run to the end, and tell the agent so."""
    calls = await open_calls(session, strand.id)
    for call in calls:
        if call.state in OPEN_CALLS:
            unsure = call.state == ToolCallState.RUNNING and call.effect
            call.state = ToolCallState.UNKNOWN if unsure else ToolCallState.CANCELLED
            call.result = f"{why} {INTERRUPTED}" if unsure else why
            call.finished_at = at
    answers = [(call, call.result) for call in calls]
    await answer_calls(session, strand, answers, step=step, at=at)


def _only_looks(box: Toolbox, call: ToolCallRow) -> bool:
    tool = box.by_name.get(call.tool)
    return tool is None or (not tool.effect and tool.verb == Verb.INSPECT)


async def _answer(hold: Hold, turn: Turn, calls: Sequence[ToolCallRow], room: Room) -> None:
    # What goes into the conversation is also shown: what is cut off here does not count as read.
    sizes = [text_tokens(call.result) for call in calls]
    limit = min(most_of_one(room.working), common_limit(sizes, int(room.left * _ROOM_SHARE)))
    answers = [
        (call, with_number(beginning(call.result, limit, f"r{call.number}"), call))
        for call in calls
    ]
    brought = [picture for call in calls for picture in of_call(call.data)]
    seen = message(brought, room.left, sees=turn.ctx.sees)
    async with hold.write() as (session, _):
        now = hold.kit.clock.now()
        await answer_calls(session, turn.strand, answers, step=turn.step, at=now)
        if seen:  # after all results, since a gateway wants those right after the calls
            kind = MessageKind.RESULT
            await add_message(session, turn.strand, seen, kind, step=turn.step, at=now)


def with_number(sent: str, call: ToolCallRow) -> str:
    """With the number under which the agent finds it again, unless it is there already."""
    if len(sent) < _WORTH_A_NUMBER or sent != call.result:
        return sent
    return f"{sent}\n[r{call.number}]"


def about(arguments: dict[str, Any], data: dict[str, Any]) -> str:
    """What a call was about, for its line in the trail."""
    words = (each for each in arguments.values() if isinstance(each, str) and each.strip())
    title = data.get("title")
    return in_one_line(title if isinstance(title, str) else next(words, ""), _LONGEST_ABOUT)


async def _run(hold: Hold, turn: Turn, call: ToolCallRow) -> None:
    tool = turn.box.by_name.get(call.tool)
    if call.state == ToolCallState.RUNNING and call.effect:
        ended = await _look_what_happened(hold, call, tool)
        if ended is not None:
            await _finish(hold, call, *ended)
            return
    if call.error:  # the model did not write a call that can be read
        await _finish(hold, call, ToolCallState.FAILED, ToolResult(call.error, failed=True))
        return
    if tool is None:
        names = ", ".join(turn.box.by_name)
        text = f"There is no tool called {call.tool}. You have: {names}."
        await _finish(hold, call, ToolCallState.FAILED, ToolResult(text, failed=True))
        return
    try:
        arguments = tool.schema.model_validate(call.arguments)
    except ValidationError as error:
        result = ToolResult(_what_is_wrong(call.tool, error), failed=True)
        await _finish(hold, call, ToolCallState.FAILED, result)
        return
    await _start(hold, call)
    result = await _perform(tool, replace(turn.ctx, call_id=call.id), arguments)
    state = ToolCallState.FAILED if result.failed else ToolCallState.DONE
    await _finish(hold, call, state, result)


async def _look_what_happened(
    hold: Hold, call: ToolCallRow, tool: Tool | None
) -> tuple[ToolCallState, ToolResult] | None:
    """What became of a call that broke off. None when nothing did, so that it may be run again.

    The ledger of actions knows, when the call was about to propose one: nothing can happen
    outside before it is written there.
    """
    action_id = record_id("act", call.id)
    for action in await hold.kit.actions.of_job(call.job_id):
        if action.id == action_id:
            text = hold.kit.actions.reply(action)
            data = {"action_id": action.id, "status": action.status}
            return ToolCallState.DONE, ToolResult(text, data, action_id=action.id)
    if tool is not None and tool.verb not in _IN_THE_WORKSPACE:
        return None
    return ToolCallState.UNKNOWN, ToolResult(INTERRUPTED, failed=True)


async def _perform(tool: Tool, ctx: ToolContext, arguments: Any) -> ToolResult:
    try:
        return await tool(ctx, arguments)
    except LeaseLost, Suspended:
        raise
    except DobbyError as error:
        return ToolResult(error.message, failed=True)
    except DATABASE_AWAY as error:  # no fault of this tool, and the agent cannot do anything
        log.warning("The database went away under the tool %s", tool.name, exc_info=True)
        raise Suspended(DatabaseGone()) from error
    except Exception:
        # A mistake in one tool must not end the job. The agent can go another way.
        log.exception("The tool %s failed in a way nobody planned for", tool.name)
        text = f"{tool.name} broke. This is a fault in Dobby, not in your call. Use another way."
        return ToolResult(text, failed=True)


async def _start(hold: Hold, call: ToolCallRow) -> None:
    async with hold.write() as (session, _):
        call.state = ToolCallState.RUNNING
        call.started_at = hold.kit.clock.now()
        await session.merge(call)
        await hold.kit.events.append(session, call.job_id, "tool.started", _about(call))


async def _finish(hold: Hold, call: ToolCallRow, state: ToolCallState, result: ToolResult) -> None:
    async with hold.write() as (session, _):
        call.state = state
        call.result = outside(result.origin, result.text) if result.origin else result.text
        call.data = result.data | stored(result.pictures)
        call.error = result.text if result.failed else ""
        call.about = about(call.arguments, result.data)
        call.action_id = result.action_id
        call.fingerprint = fingerprint([call.tool, call.arguments, call.result])
        call.finished_at = hold.kit.clock.now()
        await session.merge(call)
        data = _about(call) | {"ok": not result.failed, "result": result.data}
        if result.failed:
            data["problem"] = call.error[:300]
        await hold.kit.events.append(session, call.job_id, "tool.finished", data)


def _about(call: ToolCallRow) -> dict[str, Any]:
    return {"call_id": call.id, "tool": call.tool, "strand_id": call.strand_id, "step": call.step}


def _what_is_wrong(tool: str, error: ValidationError) -> str:
    problems = [
        f"- {'.'.join(str(part) for part in problem['loc']) or 'arguments'}: {problem['msg']}"
        for problem in error.errors(include_url=False)[:8]
    ]
    return "\n".join(
        [f"These arguments do not fit {tool}. Correct them and call it again:", *problems]
    )
