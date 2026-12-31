"""One question to the model of an agent: what it is shown, and keeping what it answers."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from sqlalchemy import func, select

from dobby.contract import SpendPurpose, StrandRole
from dobby.core.tokens import message_tokens
from dobby.gateway.errors import ContextOverflow, ImagesUnsupported
from dobby.gateway.types import ModelTurn
from dobby.store.job_state import worked_in_round
from dobby.store.tables import MessageKind, RoundRow, ToolCallRow
from dobby.store.tables.base import storable_json
from dobby.tools.base import in_one_line
from dobby.tools.viewing import KeepInView

from . import wording
from .agreement import agreement
from .calls import Room, Turn
from .cutting import ViewState, cut, reason_to_cut
from .drafting import Draft
from .equipment import Equipped, without_sight
from .findings import note_findings
from .forecast import time_left, unlikely_to_fit
from .kit import UNKNOWN_WINDOW, Hold
from .log import add_message, tell
from .opening import opening_text, writer
from .planning import FULL, names_in
from .records import View, latest_message, load_agreed, load_view
from .routing import assistants_at_work
from .shown import note_sent
from .view import WIDE, Context, Message, Stored, build, unanswered

_SHRINK = 0.75
_ATTEMPTS = 4
_AGAIN = 0.25  # of what is filled: once so much was added, what binds the agent is said again
_LONGEST_TITLE = 40  # characters of an assistant's title, in the line at each step


@dataclass(frozen=True)
class Answered:
    said: ModelTurn
    turn: Turn  # as it was asked in the end
    calls: list[ToolCallRow]
    room: Room


async def ask(hold: Hold, agent: Equipped, purpose: SpendPurpose) -> Answered:
    """One answer of the model, stored together with the tool calls in it."""
    forced = ""
    refused = 0
    while True:
        context = await _prepared(hold, agent, forced)
        try:
            said = await _send(hold, agent, context, purpose)
        except ImagesUnsupported:
            if not agent.turn.ctx.sees:
                raise
            # Nobody knew. The gateway has noted it, and the words have to do.
            agent, forced = await without_sight(hold, agent), "equipment"
            continue
        except ContextOverflow:
            if (refused := refused + 1) == _ATTEMPTS:
                raise
            # Our count of tokens, or what we know about the model, was too kind.
            tokens = int((agent.model.context_tokens or UNKNOWN_WINDOW) * _SHRINK)
            model = agent.model.model_copy(update={"context_tokens": tokens})
            agent, forced = replace(agent, model=model), "size"
            continue
        calls = await _keep(hold, agent, said, context.new)
        return Answered(said, agent.turn, calls, Room(context.for_steps, agent.working))


async def room_for_steps(hold: Hold, agent: Equipped) -> Room:
    """The same as `Answered.room`, when a restart came between the question and its calls."""
    async with hold.kit.database.session() as session:
        view = await load_view(session, agent.strand.id)
    taken = view.opening.tokens if view.opening else 0
    return Room(max(0, agent.window.room - agent.fixed - taken), agent.working)


async def start_afresh(hold: Hold, agent: Equipped, obstacle: str) -> None:
    """A view without the steps that led nowhere."""
    async with hold.kit.database.session() as session:
        view = await load_view(session, agent.strand.id)
    if view.cut is not None:
        await _cut(hold, agent, view, "stall", obstacle=obstacle)


# --- the view -----------------------------------------------------------------------------------


async def _prepared(hold: Hold, agent: Equipped, forced: str) -> Context:
    async with hold.kit.database.session() as session:
        view = await load_view(session, agent.strand.id)
        round_row = await session.get(RoundRow, (hold.job_id, agent.job.round))
    line = await _what_is_left(hold, agent)
    size = message_tokens(_line(hold, agent, line, agent.window.room))
    reason = forced or reason_to_cut(_state(agent, view, round_row, size))
    if reason:
        view = await _cut(hold, agent, view, reason, line=size)
    elif _to_say_again(agent, view):
        await _say_what_binds(hold, agent)
    await _add_line(hold, agent, _line(hold, agent, line, _tokens(view)))
    async with hold.kit.database.session() as session:
        return _context(agent, await load_view(session, agent.strand.id))


async def _cut(
    hold: Hold, agent: Equipped, view: View, reason: str, *, obstacle: str = "", line: int = 0
) -> View:
    tokens = agent.fixed + _tokens(view)
    if view.cut and view.cut.equipment == agent.fingerprint and tokens <= agent.window.room:
        await note_findings(hold, agent, view, _context(agent, view), reason)
    await cut(hold, agent, view, reason, tokens, obstacle=obstacle, line=line)
    async with hold.kit.database.session() as session:
        return await load_view(session, agent.strand.id)


def _context(agent: Equipped, view: View) -> Context:
    if view.cut is None or view.opening is None:
        raise AssertionError("a view begins with a cut")
    return build(
        agent.fixed,
        view.opening,
        view.messages,
        agent.window,
        result_limit=view.cut.result_limit,
        model=agent.strand.model,
        sees=agent.turn.ctx.sees,
    )


def _tokens(view: View) -> int:
    """Of all messages in it. Those from before the cut are counted as they are shown."""
    if view.cut is None or view.opening is None:
        return sum(each.tokens for each in view.messages)
    since = sum(each.tokens for each in view.messages if each.position > view.opening.position)
    return view.cut.tokens_after + since


def _state(agent: Equipped, view: View, round_row: RoundRow | None, line: int) -> ViewState:
    cut_row, messages = view.cut, view.messages
    new = {each.position for each in unanswered(messages)}
    writers = [each.model for each in messages if each.is_turn and each.model]
    let_go = [each for each in messages if names_in([each]) & set(agent.strand.let_go)]
    is_lead = agent.strand.role == StrandRole.LEAD
    begun = is_lead and cut_row is not None and round_row is not None
    return ViewState(
        was_cut=cut_row is not None,
        new_round=begun and round_row.first_step > cut_row.at_step,
        same_equipment=cut_row is None or cut_row.equipment == agent.fingerprint,
        same_model=not writers or writers[-1] == agent.strand.model,
        tokens=_tokens(view) + line + (0 if cut_row else agent.fixed),
        older=sum(each.tokens for each in messages if each.position not in new),
        let_go=sum(each.tokens for each in let_go if each.position not in new),
        room=agent.window.room,
        working=agent.working,
    )


def _to_say_again(agent: Equipped, view: View) -> bool:
    """In a long view the beginning is far away. In a small one the next cut comes soon anyway."""
    if agent.working < WIDE:
        return False
    said = (MessageKind.OPENING, MessageKind.BINDING)
    last = max((each.position for each in view.messages if each.kind in said), default=0)
    if view.opening is not None:
        last = max(last, view.opening.position)
    since = sum(each.tokens for each in view.messages if each.position > last)
    return since > agent.working * _AGAIN


async def _say_what_binds(hold: Hold, agent: Equipped) -> None:
    async with hold.write() as (session, job):
        records = await load_agreed(session, job, agent.strand)
    parts = agreement(
        records,
        agent.turn.ctx.limits,
        agent.window.room,
        zone=(await hold.kit.preferences.get()).timezone,
        deliverables=await hold.kit.deliverables.for_the_agent(job.id),
    )
    again = [part for part in parts if part.section != "request"]
    text = opening_text(again, {}, writer(hold.kit.prompts, agent.strand.model))
    async with hold.kit.database.session() as session:
        tokens = _tokens(await load_view(session, agent.strand.id))
    size = message_tokens({"role": "user", "content": text})
    if tokens + size > min(agent.window.room, agent.working) * FULL:
        return  # a cut comes sooner than it would help
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        await tell(session, agent.strand, text, MessageKind.BINDING, step=job.step, at=now)


async def _what_is_left(hold: Hold, agent: Equipped) -> dict[str, str]:
    kit = hold.kit
    async with hold.write() as (session, job):
        is_lead = agent.strand.role == StrandRole.LEAD
        at_work = await assistants_at_work(session, job.id) if is_lead else []
    titles = [f"{in_one_line(each.title, _LONGEST_TITLE)} (step {each.steps})" for each in at_work]
    return {
        "today": wording.moment(kit.clock.now(), (await kit.preferences.get()).timezone),
        "left": await _left(hold, agent),
        "at_work": ", ".join(titles),
    }


def _line(hold: Hold, agent: Equipped, left: dict[str, str], tokens: int) -> Message:
    """What stands at the end of a question of so many `tokens`."""
    in_view = ""
    if KeepInView.name in agent.turn.box.by_name:
        full = min(agent.window.room, agent.working)
        in_view = f"{tokens // 1_000}k of {full // 1_000}k"
    text = hold.kit.prompts.render("now", model=agent.strand.model, view=in_view, **left).text
    return {"role": "user", "content": text}


async def _add_line(hold: Hold, agent: Equipped, raw: Message) -> None:
    """One that nobody has answered is written anew."""
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        last = await latest_message(session, agent.strand.id)
        if last is not None and last.kind == MessageKind.LINE:
            last.raw, last.tokens, last.created_at = raw, message_tokens(raw), now
        else:
            await add_message(session, agent.strand, raw, MessageKind.LINE, step=job.step, at=now)


async def _left(hold: Hold, agent: Equipped) -> str:
    job, limits = agent.job, agent.turn.ctx.limits
    now = hold.kit.clock.now()
    worked = worked_in_round(job, now)
    time = time_left(limits, worked, now)
    drafts = await hold.kit.deliverables.for_the_agent(job.id)
    has_draft = any(each.current_version for each in drafts)
    warning = unlikely_to_fit(time, job.phase, worked, has_draft=has_draft)
    spend = await hold.kit.budget.summary(job.id)
    return ". ".join(filter(None, [wording.left(spend, time), warning]))


# --- the question -------------------------------------------------------------------------------


async def _send(hold: Hold, agent: Equipped, context: Context, purpose: SpendPurpose) -> ModelTurn:
    draft = Draft(hold, agent.turn.ctx)
    question = await agent.question(hold, context.messages, purpose)
    return await hold.kit.models.complete(question, draft.on_text, draft.on_call)


async def _keep(
    hold: Hold, agent: Equipped, said: ModelTurn, new: Sequence[Stored]
) -> list[ToolCallRow]:
    """`new`: what it has answered, and so has been shown."""
    async with hold.write() as (session, _):
        now = hold.kit.clock.now()
        letters = await note_sent(session, agent.strand, new, at=now)
        message = await add_message(
            session,
            agent.strand,
            said.raw,
            MessageKind.SAID,
            step=agent.turn.step,
            at=now,
            model=agent.strand.model,
        )
        # Over all agents of the job, whose row is locked: two that call at once take turns here.
        last = await session.scalar(
            select(func.max(ToolCallRow.number)).where(ToolCallRow.job_id == hold.job_id)
        )
        calls = []
        for number, call in enumerate(said.tool_calls, start=(last or 0) + 1):
            tool = agent.turn.box.by_name.get(call.name)
            row = ToolCallRow(
                job_id=hold.job_id,
                number=number,
                strand_id=agent.strand.id,
                message_id=message.id,
                call_id=call.id,
                step=agent.turn.step,
                tool=call.name,
                arguments=storable_json(call.arguments),  # we go on with what is stored
                effect=tool.effect if tool else False,
                error=call.error or "",
            )
            session.add(row)
            calls.append(row)
        await session.flush()
    if letters:
        await hold.kit.events.live(hold.job_id, "material.covered", {"letters": letters})
    return calls
