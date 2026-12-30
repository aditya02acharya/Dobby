"""One question to the model of an agent: what it is shown, and keeping what it answers."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from sqlalchemy import func, select

from dobby.contract import Capability, ModelInfo, Profile, SpendPurpose, StrandRole
from dobby.gateway.errors import ContextOverflow
from dobby.gateway.types import ModelCall, ModelTurn
from dobby.jobs.state import elapsed
from dobby.prompts.registry import RenderedPrompt
from dobby.store.tables import JobRow, MessageKind, StrandRow, ToolCallRow
from dobby.store.tables.base import storable_json
from dobby.tools.base import Tool, ToolContext
from dobby.tools.toolbox import Toolbox, spec_tokens
from dobby.tools.workspace import supplied_items

from . import wording
from .calls import Turn
from .compaction import summarise
from .context import Context, Records, Window, build_context
from .drafting import Draft
from .forecast import time_left, unlikely_to_fit
from .kit import UNKNOWN_WINDOW, Hold
from .log import add_message
from .previous import previous_result
from .records import StrandRecords, conversation, load_strand, state_of

_OUTPUT = 16_000  # tokens; enough for a long chapter in one call
_OUTPUT_SHARE = 0.25  # of the window at most
_SHRINK = 0.75
_ATTEMPTS = 4


@dataclass(frozen=True)
class Equipped:
    """An agent with its instructions and tools for this step."""

    job: JobRow
    strand: StrandRow
    model: ModelInfo
    prompt: RenderedPrompt
    turn: Turn


@dataclass(frozen=True)
class Answered:
    said: ModelTurn
    calls: list[ToolCallRow]


async def equip(
    hold: Hold, job: JobRow, strand: StrandRow, prompt: str, *own_tools: Tool
) -> Equipped:
    kit = hold.kit
    # A model without tool calling still works: the gateway writes the tools into its text.
    model = await hold.model(strand.model)
    limits = await kit.policy.effective(job.id)
    ctx = ToolContext(
        job_id=job.id,
        strand_id=strand.id,
        role=strand.role,
        limits=limits,
        profile=model.profile,
        step=job.step,
        epoch=hold.lease.epoch,
        say=hold.say if strand.role == StrandRole.LEAD else hold.speaker(strand.id),
    )
    tools = [*kit.tools, *own_tools]
    if strand.role == StrandRole.LEAD:  # which answers for what other systems are asked to do
        tools += await kit.connections.tools(job.id, taken={tool.name for tool in tools})
    window = model.context_tokens or UNKNOWN_WINDOW
    box = Toolbox.for_agent(tools, ctx, kit.prompts, strand.model, window)
    if prompt == "lead" and model.profile == Profile.GUIDED:
        prompt = "lead.guided"
    rendered = kit.prompts.render(prompt, model=strand.model)
    await kit.prompts.record(job.id, rendered, *box.prompts)
    return Equipped(job, strand, model, rendered, Turn(strand, job.step, box, ctx, window))


async def ask(hold: Hold, agent: Equipped, purpose: SpendPurpose) -> Answered:
    """One answer of the model, stored together with the tool calls in it."""
    window = _window(agent.model)
    for attempt in range(1, _ATTEMPTS + 1):
        context = await _context(hold, agent, window)
        try:
            said = await _send(hold, agent, context, window, purpose)
        except ContextOverflow:
            if attempt == _ATTEMPTS:
                raise
            # Our count of tokens, or what we know about the model, was too kind.
            window = replace(window, tokens=int(window.tokens * _SHRINK))
            continue
        return Answered(said, await _keep(hold, agent, said))
    raise AssertionError  # the last attempt returned or raised


def _window(model: ModelInfo) -> Window:
    tokens = model.context_tokens or UNKNOWN_WINDOW
    output = min(model.max_output_tokens or _OUTPUT, _OUTPUT, int(tokens * _OUTPUT_SHARE))
    return Window(tokens, output)


async def _context(hold: Hold, agent: Equipped, window: Window) -> Context:
    context = await _build(hold, agent, window)
    if context.summarise and await summarise(hold, agent.strand):
        context = await _build(hold, agent, window)
    return context


async def _build(hold: Hold, agent: Equipped, window: Window) -> Context:
    kit, limits = hold.kit, agent.turn.ctx.limits
    async with hold.write() as (session, job):
        records = await load_strand(session, job, agent.strand)
    deliverables = await kit.deliverables.of_job(job.id)
    state = state_of(
        records,
        limits,
        deliverables,
        now=kit.clock.now(),
        zone=(await kit.preferences.get()).timezone,
        advice=await kit.memory.advise(job.id),
    )

    def render(values: Mapping[str, str]) -> str:
        return kit.prompts.render("state", model=agent.strand.model, **values).text

    return build_context(
        Records(
            system=agent.prompt.text,
            tool_tokens=sum(map(spec_tokens, agent.turn.box.specs)),
            request=_request(records),
            background=await _background(hold, records),
            state=state,
            render_state=render,
            messages=conversation(records),
            left=await _left(hold, agent, has_draft=any(d.current_version for d in deliverables)),
            model=agent.strand.model,
        ),
        window,
    )


def _request(records: StrandRecords) -> str:
    if records.strand.role != StrandRole.LEAD:
        return f"<assignment>\n{records.strand.assignment}\n</assignment>"
    return f"<request>\n{records.job.request}\n</request>"


async def _background(hold: Hold, records: StrandRecords) -> str:
    if records.strand.role != StrandRole.LEAD:
        return ""  # the lead says in each assignment what an assistant needs
    supplied = wording.supplied(await supplied_items(hold.kit.database, records.job.id))
    return "\n\n".join(filter(None, [supplied, await previous_result(hold, records.job)]))


async def _left(hold: Hold, agent: Equipped, *, has_draft: bool) -> str:
    job, limits = agent.job, agent.turn.ctx.limits
    now = hold.kit.clock.now()
    worked, _ = elapsed(job, now)
    time = time_left(limits, worked, now)
    warning = unlikely_to_fit(time, job.phase, worked, has_draft=has_draft)
    spend = await hold.kit.budget.summary(job.id)
    return ". ".join(filter(None, [wording.left(spend, time), warning]))


async def _send(
    hold: Hold, agent: Equipped, context: Context, window: Window, purpose: SpendPurpose
) -> ModelTurn:
    strand = agent.strand
    draft = Draft(hold, agent.turn.ctx)
    call = ModelCall(
        model_ref=strand.model,
        system=agent.prompt.text,
        messages=context.messages,
        tools=agent.turn.box.specs,
        parallel_tools=agent.model.profile != Profile.GUIDED and _may(agent.model.parallel_tools),
        purpose=purpose,
        job_id=hold.job_id,
        strand_id=strand.id,
        max_output=window.output,
    )
    return await hold.kit.models.complete(call, draft.on_text, draft.on_call)


def _may(capability: Capability) -> bool:
    return capability.value is not False


async def _keep(hold: Hold, agent: Equipped, said: ModelTurn) -> list[ToolCallRow]:
    async with hold.write() as (session, _):
        now = hold.kit.clock.now()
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
    return calls
