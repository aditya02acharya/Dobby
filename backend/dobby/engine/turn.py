"""One question to the model of an agent: what it is shown, and keeping what it answers."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from sqlalchemy import func, select

from dobby.contract import (
    Capability,
    DeliverableKind,
    EffectiveLimits,
    MaterialUse,
    ModelInfo,
    Profile,
    SpendPurpose,
    StrandRole,
)
from dobby.gateway.errors import ContextOverflow, ImagesUnsupported
from dobby.gateway.types import ModelCall, ModelTurn
from dobby.jobs.state import worked_in_round
from dobby.prompts.registry import RenderedPrompt
from dobby.sources.material_rows import Item, items_of
from dobby.store.tables import DeliverableRow, JobRow, MessageKind, StrandRow, ToolCallRow
from dobby.store.tables.base import storable_json
from dobby.tools.base import Tool, ToolContext
from dobby.tools.looking import worth_seeing
from dobby.tools.toolbox import Toolbox, spec_tokens

from . import wording
from .calls import Turn
from .compaction import summarise
from .context import Context, Records, Window, build_context
from .drafting import Draft
from .forecast import time_left, unlikely_to_fit
from .kit import UNKNOWN_WINDOW, Hold, ModelUnfit
from .log import add_message
from .pictures import attached
from .previous import previous_result
from .records import StrandRecords, conversation, load_strand, state_of
from .shown import note_looked

_BUILT = frozenset(  # by a program, unlike a text
    {
        DeliverableKind.SPREADSHEET, DeliverableKind.ANALYSIS, DeliverableKind.SOFTWARE,
        DeliverableKind.DESIGN,
    }
)  # fmt: skip
_MAKING = ("lead", "lead.guided", "direct_answer")  # prompts of whoever writes deliverables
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
    room: int  # tokens that all steps together may take in the next question


async def equip(
    hold: Hold, job: JobRow, strand: StrandRow, prompt: str, *own_tools: Tool
) -> Equipped:
    kit = hold.kit
    # A model without tool calling still works: the gateway writes the tools into its text.
    model = await hold.model(strand.model)
    limits = await kit.policy.effective(job.id)
    material, kinds = await _at_hand(hold, job.id)
    to_see, sees = worth_seeing((item.name for item in material), kinds), _may(model.vision)
    to_change = any(item.use == MaterialUse.CHANGE for item in material)
    ctx = ToolContext(
        job_id=job.id,
        strand_id=strand.id,
        role=strand.role,
        limits=limits,
        profile=model.profile,
        step=job.step,
        epoch=hold.lease.epoch,
        to_change=to_change,
        to_build=to_change or bool(_BUILT & kinds),
        has_look=any(item.use == MaterialUse.LOOK for item in material),
        sees=sees,
        eyes=await _eyes(hold, job, limits) if to_see and not sees else "",
        to_see=to_see,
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
    guides = list[RenderedPrompt]()
    if DeliverableKind.INTERACTIVE in kinds and prompt in _MAKING:
        guides.append(kit.prompts.render("interactive_page", model=strand.model))
    await kit.prompts.record(job.id, rendered, *guides, *box.prompts)
    rendered = replace(rendered, text="\n\n".join(each.text for each in (rendered, *guides)))
    return Equipped(job, strand, model, rendered, Turn(strand, job.step, box, ctx, window))


async def _at_hand(hold: Hold, job_id: str) -> tuple[Sequence[Item], set[DeliverableKind]]:
    """What the person gave, and the kinds of what is promised or written. They seldom change from
    step to step, and so the tools do not either."""
    kinds = select(DeliverableRow.kind).where(DeliverableRow.job_id == job_id)
    async with hold.kit.database.session() as session:
        material, promised = await items_of(session, job_id), set(await session.scalars(kinds))
    for item in material:
        if item.use == MaterialUse.LOOK:
            await hold.kit.looks.of_file(item.file)  # read once; from then on the agent is told
    return material, promised


async def _eyes(hold: Hold, job: JobRow, limits: EffectiveLimits) -> str:
    """The review model, if it sees and the limits permit it. The agent's own does not."""
    ref = job.review_model or (await hold.kit.preferences.get()).review_model
    if not ref or ref == job.model or (limits.allowed_models and ref not in limits.allowed_models):
        return ""
    try:
        return ref if _may((await hold.model(ref)).vision) else ""
    except ModelUnfit:
        return ""


async def ask(hold: Hold, agent: Equipped, purpose: SpendPurpose) -> Answered:
    """One answer of the model, stored together with the tool calls in it."""
    window, sees = _window(agent.model), agent.turn.ctx.sees
    attempt = 1
    while True:
        context = await _context(hold, agent, window, sees=sees)
        try:
            said = await _send(hold, agent, context, window, purpose)
        except ImagesUnsupported:
            if not sees:
                raise
            sees = False  # nobody knew. The gateway has noted it, and the words have to do
            continue
        except ContextOverflow:
            if attempt == _ATTEMPTS:
                raise
            # Our count of tokens, or what we know about the model, was too kind.
            window = replace(window, tokens=int(window.tokens * _SHRINK))
            attempt += 1
            continue
        await _note_looked(hold, agent, context.seen)
        return Answered(said, await _keep(hold, agent, said), context.for_steps)


async def room_for_steps(hold: Hold, agent: Equipped) -> int:
    """The same as `Answered.room`, when a restart came between the question and its calls."""
    context = await _build(hold, agent, _window(agent.model), agent.turn.ctx.sees)
    return context.for_steps


def _window(model: ModelInfo) -> Window:
    tokens = model.context_tokens or UNKNOWN_WINDOW
    output = min(model.max_output_tokens or _OUTPUT, _OUTPUT, int(tokens * _OUTPUT_SHARE))
    return Window(tokens, output)


async def _context(hold: Hold, agent: Equipped, window: Window, *, sees: bool) -> Context:
    context = await _build(hold, agent, window, sees)
    if context.summarise and await summarise(hold, agent.strand):
        context = await _build(hold, agent, window, sees)
    return context


async def _build(hold: Hold, agent: Equipped, window: Window, sees: bool) -> Context:
    kit, limits = hold.kit, agent.turn.ctx.limits
    async with hold.write() as (session, job):
        records = await load_strand(session, job, agent.strand)
    deliverables = await kit.deliverables.for_the_agent(job.id)
    state = state_of(
        records,
        limits,
        deliverables,
        now=kit.clock.now(),
        zone=(await kit.preferences.get()).timezone,
        kept=await kit.kept.beside(job.id) if agent.strand.role == StrandRole.LEAD else [],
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
            sees=sees,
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
    return await previous_result(hold, records.job)


async def _left(hold: Hold, agent: Equipped, *, has_draft: bool) -> str:
    job, limits = agent.job, agent.turn.ctx.limits
    now = hold.kit.clock.now()
    worked = worked_in_round(job, now)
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
        messages=await attached(hold.kit.blobs, context.messages),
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


async def _note_looked(hold: Hold, agent: Equipped, calls: Sequence[str]) -> None:
    """Pages count as looked at once a model that sees has really been sent them."""
    if not calls:
        return
    async with hold.write() as (session, _):
        now = hold.kit.clock.now()
        letters = await note_looked(session, agent.strand, calls, at=now)
    if letters:
        await hold.kit.events.live(hold.job_id, "material.covered", {"letters": letters})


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
