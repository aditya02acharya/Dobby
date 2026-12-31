"""One step of the agent that leads a job."""

from sqlalchemy import func, select

from dobby.contract import JobMode, Phase, Profile, SpendPurpose
from dobby.gateway.types import Finish, ModelTurn
from dobby.store.tables import (
    DecisionRow,
    JobRow,
    MessageKind,
    MessageRow,
    StrandRow,
    ToolCallRow,
    ToolCallState,
)
from dobby.tools.assistants import DirectAssistants
from dobby.tools.base import Tool
from dobby.tools.finishing import WAITING, Delegate, Submit

from . import news, wording
from .agents import lead_strand
from .calls import run_calls
from .crew import Crew
from .ending import keep_money
from .equipment import Equipped, equip
from .handover import mark_given, not_given
from .kit import UNKNOWN_WINDOW, Hold
from .log import open_calls, tell
from .progress import anything_made, anything_new, moving_again, react
from .routing import has_news, note_seen
from .silence import LEAST_TEXT, MOST_SILENT, keep_better_text, keep_text, remind, silent_turns
from .team import Team
from .timekeeping import time_allows
from .turn import ask, room_for_steps
from .waiting import carry_out_what_was_approved, wait_for_decisions

_MOST_CUT_OFF = 3
_WIDE_ENOUGH = 32_000  # tokens; below that a lead has no tool to direct its assistants
_ALONE = 8  # steps beside its assistants without a word from anybody, before the engine waits


async def work(hold: Hold, crew: Crew) -> None:
    """Afterwards the job is still at work, being closed or checked, or waiting for a person."""
    strand = await lead_strand(hold)
    async with hold.kit.database.session() as session:
        unfinished = await open_calls(session, strand.id)
        if unfinished and await has_news(session, strand.id):
            crew.wake()  # what it waited for when a worker died or the job rested can wait
    if not unfinished:
        await carry_out_what_was_approved(hold)
        await news.pass_on(hold, strand.id)
        if not await crew.is_busy():
            await _give_reports(hold, crew, strand)
    if not await time_allows(hold, crew, await hold.read()):
        return
    await crew.start()
    async with hold.write() as (session, job):
        if not unfinished:
            job.step += 1
            await hold.kit.events.append(session, job.id, "step.started", {"step": job.step})
        before = await anything_made(session, job.id)

    prompt = "direct_answer" if job.mode == JobMode.DIRECT else "lead"
    agent = await equip(hold, job, strand, prompt, *await _about_assistants(hold, crew, job))
    await keep_money(hold, job)
    if agent.turn.box.left_out:
        await _note_missing_tools(hold, agent)
    said, turn = None, agent.turn
    if unfinished:
        room = await room_for_steps(hold, agent)
    else:
        answered = await ask(hold, agent, SpendPurpose.WORK)
        async with hold.write() as (session, job):
            await note_seen(session, job, strand.id)
        said, turn, unfinished, room = answered.said, answered.turn, answered.calls, answered.room
    if unfinished:
        done = await run_calls(hold, turn, unfinished, room)
        submitted = any(
            call.tool == Submit.name and call.state == ToolCallState.DONE for call in done
        )
    else:
        submitted = said is not None and await _only_text(hold, crew, agent, said)
    await _end_step(hold, crew, agent, before, submitted=submitted)


async def _about_assistants(hold: Hold, crew: Crew, job: JobRow) -> list[Tool]:
    settings = await hold.kit.preferences.get()
    if not settings.max_assistants:
        return []
    team = Team(hold, crew)
    model = await hold.model(job.model)
    wide = (model.context_tokens or UNKNOWN_WINDOW) >= _WIDE_ENOUGH
    if model.profile == Profile.GUIDED or not wide:
        return [Delegate(team)]
    return [Delegate(team), DirectAssistants(team)]


async def _end_step(
    hold: Hold, crew: Crew, agent: Equipped, before: int, *, submitted: bool
) -> None:
    async with hold.write() as (session, job):
        made = await anything_made(session, job.id) > before
        progressed = made or await anything_new(session, agent.strand.id, job.step)
        data = {"step": job.step, "strand_id": agent.strand.id, "new": progressed}
        await hold.kit.events.append(session, job.id, "step.finished", data)
    if submitted:
        await moving_again(hold)
        await carry_out_what_was_approved(hold)
        if await news.pass_on(hold, agent.strand.id):
            return  # the agent has not seen this yet, so it looks at its work once more
        if await _nothing_more(hold, crew, agent.strand):
            return
        if not await wait_for_decisions(hold):
            async with hold.write() as (session, job):
                await hold.enter(session, job, Phase.CHECK)
    elif await crew.is_busy():
        await _beside_assistants(hold, crew, agent.strand)
    else:
        if progressed:
            await moving_again(hold)
        await react(hold, agent, progressed=progressed)


async def _beside_assistants(hold: Hold, crew: Crew, strand: StrandRow) -> None:
    """While they work, a step of the lead that brings nothing is no standstill."""
    await moving_again(hold)
    async with hold.write() as (session, job):
        told = await session.scalar(
            select(func.max(MessageRow.step)).where(
                MessageRow.strand_id == strand.id, MessageRow.kind == MessageKind.NEWS
            )
        )
        turned_to_them = await session.scalar(
            select(func.max(ToolCallRow.step)).where(
                ToolCallRow.strand_id == strand.id,
                ToolCallRow.tool.in_((Delegate.name, DirectAssistants.name)),
            )
        )
    if job.step - max(told or 0, turned_to_them or 0) >= _ALONE:
        await _nothing_more(hold, crew, strand)


async def _nothing_more(hold: Hold, crew: Crew, strand: StrandRow) -> bool:
    """The lead has nothing left to do, whichever way it showed that. While assistants work, the
    engine waits for them without asking it. True when it has to be asked again."""
    if not await crew.is_busy():
        return await _give_reports(hold, crew, strand)
    await hold.say(WAITING)
    await crew.wait()
    await _give_reports(hold, crew, strand)
    return True


async def _give_reports(hold: Hold, crew: Crew, strand: StrandRow) -> bool:
    """Tell the lead what has been reported and not given to it as the result of a call."""
    window = await hold.window()
    async with hold.write() as (session, job):
        if not await not_given(session, job.id, job.round):
            return False
        told = await crew.news(session, job, window)
        now = hold.kit.clock.now()
        await tell(session, strand, told.text, MessageKind.NEWS, step=job.step, at=now)
        await mark_given(session, told.reported, job.step)
    return True


async def _only_text(hold: Hold, crew: Crew, agent: Equipped, said: ModelTurn) -> bool:
    """The agent called no tool. True when what it said amounts to handing in the work."""
    async with hold.kit.database.session() as session:
        silent = await silent_turns(session, agent.strand.id, agent.job.progress_step)
    if said.finish == Finish.LENGTH and silent <= _MOST_CUT_OFF:
        await _remind(hold, agent, "cut_off")
        return False
    if await crew.is_busy():
        return True  # "I am waiting for my assistants" is no answer, and it need not say it twice
    answers = agent.job.mode == JobMode.DIRECT and said.finish == Finish.STOP and said.text.strip()
    again = silent >= MOST_SILENT
    if answers and (
        await keep_text(hold, said.text) or await keep_better_text(hold, said.text, again=again)
    ):
        return True  # a small model often just answers, and that is checked like any other answer
    if silent < MOST_SILENT:
        await _remind(hold, agent, "nudge")
        return False
    if said.finish in (Finish.REFUSAL, Finish.CONTENT_FILTER):
        await _note_once(hold, "The model declined to do this work.", said.text[:1_000])
    elif len(said.text) >= LEAST_TEXT:
        await keep_text(hold, said.text)
    return True


async def _remind(hold: Hold, agent: Equipped, prompt: str) -> None:
    async with hold.write() as (session, job):
        await remind(hold, session, agent.strand, prompt, step=job.step)


async def _note_missing_tools(hold: Hold, agent: Equipped) -> None:
    names = ", ".join(agent.turn.box.left_out)
    text = f"{agent.model.name} {wording.FEWER_TOOLS}"
    await _note_once(hold, text, f"Left out: {names}. Choose a model with a larger context window.")


async def _note_once(hold: Hold, text: str, rationale: str) -> None:
    async with hold.write() as (session, job):
        known = select(DecisionRow.id).where(DecisionRow.job_id == job.id, DecisionRow.text == text)
        if await session.scalar(known.limit(1)):
            return
        now = hold.kit.clock.now()
        session.add(DecisionRow(job_id=job.id, text=text, rationale=rationale, by="engine", at=now))
        await hold.kit.events.append(session, job.id, "decision", {"text": text})
