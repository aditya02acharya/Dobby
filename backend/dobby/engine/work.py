"""One step of the agent that leads a job."""

from pathlib import PurePosixPath

from sqlalchemy import select

from dobby.contract import JobMode, Phase, SpendPurpose
from dobby.gateway.types import Finish, ModelTurn
from dobby.store.tables import DecisionRow, StrandRow, ToolCallState
from dobby.tools.finishing import Delegate, Submit

from . import news
from .agents import lead_strand
from .calls import run_calls
from .kit import Hold
from .log import open_calls, silent_turns, tell
from .progress import moving_again, progress_made, react
from .team import Team
from .timekeeping import time_allows
from .turn import Equipped, ask, equip
from .waiting import wait_for_decisions

_LEAST_TEXT = 200  # characters; a shorter text is a remark and not a result
_TEXT_FILES = (".md", ".txt")
_MOST_SILENT = 2  # turns without a tool call before the work is taken as handed in
_MOST_CUT_OFF = 3


async def work(hold: Hold) -> None:
    """Afterwards the job is still at work, being checked, or waiting for a person."""
    strand = await lead_strand(hold)
    async with hold.kit.database.session() as session:
        unfinished = await open_calls(session, strand.id)
    if not unfinished:
        await _carry_out_what_was_approved(hold)
        if await news.pass_on(hold, strand.id):
            await hold.kit.checks.plan(hold.job_id)
        if not await time_allows(hold, await hold.read()):
            return
    async with hold.write() as (session, job):
        if not unfinished:
            job.step += 1
            await hold.kit.events.append(session, job.id, "step.started", {"step": job.step})
        before = await progress_made(session, job.id)

    prompt = "direct_answer" if job.mode == JobMode.DIRECT else "lead"
    agent = await equip(hold, job, strand, prompt, *await _team(hold))
    if agent.turn.box.left_out:
        await _note_missing_tools(hold, agent)
    said = None
    if not unfinished:
        answered = await ask(hold, agent, SpendPurpose.WORK)
        said, unfinished = answered.said, answered.calls
    if unfinished:
        done = await run_calls(hold, agent.turn, unfinished)
        submitted = any(
            call.tool == Submit.name and call.state == ToolCallState.DONE for call in done
        )
    else:
        submitted = said is not None and await _only_text(hold, agent, said)
    await _end_step(hold, agent, before, submitted=submitted)


async def _team(hold: Hold) -> list[Delegate]:
    settings = await hold.kit.preferences.get()
    return [Delegate(Team(hold))] if settings.max_assistants else []


async def _end_step(hold: Hold, agent: Equipped, before: int, *, submitted: bool) -> None:
    async with hold.write() as (session, job):
        progressed = await progress_made(session, job.id) > before
        data = {"step": job.step, "strand_id": agent.strand.id, "new": progressed}
        await hold.kit.events.append(session, job.id, "step.finished", data)
    if submitted:
        await moving_again(hold)
        if await news.pass_on(hold, agent.strand.id):
            return  # the agent has not seen this yet, so it looks at its work once more
        if not await wait_for_decisions(hold):
            async with hold.write() as (session, job):
                await hold.enter(session, job, Phase.CHECK)
    elif progressed:
        await moving_again(hold)
    else:
        await react(hold, agent.strand)


async def _carry_out_what_was_approved(hold: Hold) -> None:
    for action_id in await hold.kit.actions.ready(hold.job_id):
        await hold.say("Carrying out what was approved")
        await hold.kit.actions.run(action_id)


async def _only_text(hold: Hold, agent: Equipped, said: ModelTurn) -> bool:
    """The agent called no tool. True when what it said amounts to handing in the work."""
    async with hold.kit.database.session() as session:
        silent = await silent_turns(session, agent.strand.id, agent.job.progress_step)
    if said.finish == Finish.LENGTH and silent <= _MOST_CUT_OFF:
        await _remind(hold, agent.strand, "cut_off")
        return False
    answers = agent.job.mode == JobMode.DIRECT and said.finish == Finish.STOP and said.text.strip()
    if answers and await _keep_text(hold, said.text):
        return True  # a small model often just answers, and that is checked like any other answer
    if silent < _MOST_SILENT:
        await _remind(hold, agent.strand, "nudge")
        return False
    if said.finish in (Finish.REFUSAL, Finish.CONTENT_FILTER):
        await _note_once(hold, "The model declined to do this work.", said.text[:1_000])
    elif len(said.text) >= _LEAST_TEXT:
        await _keep_text(hold, said.text)
    return True


async def _remind(hold: Hold, strand: StrandRow, prompt: str) -> None:
    text = hold.kit.prompts.render(prompt, model=strand.model).text
    async with hold.write() as (session, job):
        await tell(session, strand, text, step=job.step, at=hold.kit.clock.now())


async def _keep_text(hold: Hold, text: str) -> bool:
    """Store what the agent wrote as the one text file that is still empty."""
    empty = [
        each
        for each in await hold.kit.deliverables.of_job(hold.job_id)
        if not each.current_version and PurePosixPath(each.filename).suffix in _TEXT_FILES
    ]
    if len(empty) != 1:
        return False
    await hold.kit.deliverables.write(hold.job_id, empty[0].id, text.strip().encode())
    return True


async def _note_missing_tools(hold: Hold, agent: Equipped) -> None:
    names = ", ".join(agent.turn.box.left_out)
    text = f"{agent.model.name} reads too little at once for all tools, so it works without some."
    await _note_once(hold, text, f"Left out: {names}. Choose a model with a larger context window.")


async def _note_once(hold: Hold, text: str, rationale: str) -> None:
    async with hold.write() as (session, job):
        known = select(DecisionRow.id).where(DecisionRow.job_id == job.id, DecisionRow.text == text)
        if await session.scalar(known.limit(1)):
            return
        now = hold.kit.clock.now()
        session.add(DecisionRow(job_id=job.id, text=text, rationale=rationale, by="engine", at=now))
        await hold.kit.events.append(session, job.id, "decision", {"text": text})
