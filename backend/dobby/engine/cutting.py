"""Making an agent's view small again in one go, which is called a cut.

It is stored in one transaction together with the opening that the agent starts from. What binds
the agent is in it word for word, and so is what it has not answered yet, as far as there is room.
"""

import asyncio
from dataclasses import dataclass

from sqlalchemy import func, select

from dobby.contract import StrandRole
from dobby.jobs.last_results import with_last_results
from dobby.store.tables import CutRow, MessageKind, StrandRow
from dobby.store.tables.base import JsonDict

from .agreement import KEPT, agreement
from .equipment import Equipped
from .handover import mark_given
from .kept import load_kept
from .kit import Hold
from .log import add_message
from .opening import opening_message, writer
from .planning import FULL, Ground, Sizes, plan
from .previous import previous_result
from .records import View, load_strand
from .stand_of_work import done_outside, what_stands
from .view import WIDE

_FULL_IN_SMALL = 0.90
_WORTH_CUTTING = 0.05  # less than this and it would be done again at each step
_MUCH_LET_GO = 0.25
_FRESH = ("start", "round", "stall")  # nothing of the steps before is taken along
_AT_THE_END = ("material", "accepted", "guesses", "facts", "conflicts")  # beside what was found


@dataclass(frozen=True)
class ViewState:
    """What decides whether the view is cut before the next question. Sizes in tokens."""

    was_cut: bool
    new_round: bool
    same_equipment: bool
    same_model: bool
    tokens: int  # of the next question
    older: int  # of steps that the agent has answered
    let_go: int
    room: int
    working: int


def reason_to_cut(state: ViewState) -> str:
    """ "" or the reason, as `CutRow.reason` has it."""
    full = min(state.room, state.working)
    is_full = state.tokens > full * (FULL if state.working >= WIDE else _FULL_IN_SMALL)
    if not state.was_cut:
        return "start"
    if state.new_round:
        return "round"
    if is_full and not state.same_model:
        return "model"
    if not state.same_equipment:
        return "equipment"
    if state.tokens > state.room or (is_full and state.older > full * _WORTH_CUTTING):
        return "size"
    return "let_go" if state.let_go > full * _MUCH_LET_GO else ""


async def cut(
    hold: Hold,
    agent: Equipped,
    view: View,
    reason: str,
    tokens: int,
    *,
    obstacle: str = "",
    line: int = 0,
) -> None:
    """`tokens` are those of the question as it would be without it, and `line` those of what is
    still added at its end."""
    ground, kept = await _ground(hold, agent, view, reason, obstacle)
    window = agent.window
    sizes = Sizes(agent.fixed, window.room - line, agent.working, window.tokens)
    render = writer(hold.kit.prompts, agent.strand.model)
    done = await asyncio.to_thread(plan, ground, sizes, render)
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        strand = await session.get_one(StrandRow, agent.strand.id)
        opening = await add_message(
            session, strand, opening_message(done.text), MessageKind.OPENING, step=job.step, at=now
        )
        last = await session.scalar(
            select(func.max(CutRow.number)).where(CutRow.strand_id == strand.id)
        )
        session.add(
            CutRow(
                strand_id=strand.id,
                number=(last or 0) + 1,
                job_id=job.id,
                at_step=job.step,
                reason=reason,
                tail_from=min(done.tail_from, opening.position),
                opening_id=opening.id,
                result_limit=done.result_limit,
                equipment=agent.fingerprint,
                tokens_before=tokens,
                tokens_after=done.tokens,
                parts=[part.as_row() for part in done.parts],
                created_at=now,
            )
        )
        stays = {part.ref for part in done.parts if part.group == KEPT}
        kept = [row for row in kept if row["ref"] in stays]
        strand.kept, strand.let_go = kept, []
        given = [part.ref for part in ground.found if part.section == "reports"]
        await mark_given(session, given, job.step)
    agent.strand.kept, agent.strand.let_go = kept, []


async def _ground(
    hold: Hold, agent: Equipped, view: View, reason: str, obstacle: str
) -> tuple[Ground, list[JsonDict]]:
    kit, strand = hold.kit, agent.strand
    is_lead = strand.role == StrandRole.LEAD
    async with hold.write() as (session, job):
        records = await load_strand(session, job, strand)
    deliverables = await kit.deliverables.for_the_agent(job.id)
    checks = await kit.checks.list(job.id)
    async with kit.database.session() as session:
        checks = await with_last_results(session, job.id, checks)
    rows, kept = await load_kept(hold, agent, new_round=reason == "round")
    zone = (await kit.preferences.get()).timezone
    binding = agreement(
        records,
        agent.turn.ctx.limits,
        agent.window.room,
        zone=zone,
        previous=await previous_result(hold, job) if is_lead else "",
        kept=await kit.kept.beside(job.id) if is_lead else [],
        deliverables=deliverables,
        done=done_outside(records.actions, zone, agent.window.room) if is_lead else "",
    )
    known = what_stands(records, deliverables, checks)
    if agent.found:
        known = [each for each in known if each.section in _AT_THE_END]
    ground = Ground(
        binding=binding,
        kept=kept,
        found=agent.found,
        known=known,
        calls=records.calls,
        earlier_calls=records.earlier_calls,
        messages=view.messages,
        asked=[row["ref"] for row in strand.kept],
        said={"obstacle": obstacle},
        let_go=frozenset(strand.let_go),
        fresh=reason in _FRESH or bool(agent.found),
        sees=agent.turn.ctx.sees,
    )
    return ground, rows
