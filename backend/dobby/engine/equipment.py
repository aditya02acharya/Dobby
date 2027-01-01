"""An agent with its instructions and tools for a step, and how much it can have in view."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from functools import cached_property

from sqlalchemy import select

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
from dobby.core.canonical import fingerprint
from dobby.core.tokens import text_tokens
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import RenderedPrompt
from dobby.sources.material_rows import Item, items_of
from dobby.store.tables import DeliverableRow, JobRow, StrandRow
from dobby.tools.base import Tool, ToolContext
from dobby.tools.looking import worth_seeing
from dobby.tools.toolbox import Toolbox, spec_tokens

from .agreement import Part
from .calls import Turn
from .kit import UNKNOWN_WINDOW, Hold, ModelUnfit
from .pictures import attached
from .view import Message, Window, window_of, working_size

_BUILT = frozenset(  # by a program, unlike a text
    {
        DeliverableKind.SPREADSHEET, DeliverableKind.ANALYSIS, DeliverableKind.SOFTWARE,
        DeliverableKind.DESIGN,
    }
)  # fmt: skip
_MAKING = ("lead", "lead.guided", "direct_answer")  # prompts of whoever writes deliverables
# Long ones, that only some results need: by the name under which the agent opens them.
_FORM = "guides/form.md"
_GUIDES = {
    _FORM: "form",
    "guides/pages.md": "page_reference",
    "guides/drawing.md": "drawing",
    "guides/questions.md": "interactive_page",
}


@dataclass(frozen=True)
class Equipped:
    job: JobRow
    strand: StrandRow
    model: ModelInfo
    prompt: RenderedPrompt
    used: tuple[RenderedPrompt, ...]  # with those of the tools
    turn: Turn
    dearer_from: int | None = None  # tokens of a question from which on the model costs more
    found: tuple[Part, ...] = ()  # what it has to have in view whatever else goes

    @property
    def window(self) -> Window:
        return window_of(self.model)

    @property
    def working(self) -> int:
        """Tokens of the window that are filled at most."""
        return working_size(self.model, self.strand.role, self.dearer_from)

    @cached_property
    def fixed(self) -> int:
        """Tokens of what comes before the first message."""
        return text_tokens(self.prompt.text) + sum(map(spec_tokens, self.turn.box.specs))

    @cached_property
    def fingerprint(self) -> str:
        """The same for as long as nothing changes before the first message, or in how pictures are
        shown."""
        specs = [asdict(spec) for spec in self.turn.box.specs]
        return fingerprint([self.prompt.text, specs, self.turn.ctx.sees])

    async def question(
        self, hold: Hold, messages: Sequence[Message], purpose: SpendPurpose
    ) -> ModelCall:
        return ModelCall(
            model_ref=self.strand.model,
            system=self.prompt.text,
            messages=await attached(hold.kit.blobs, messages),
            tools=self.turn.box.specs,
            parallel_tools=self.model.profile != Profile.GUIDED and may(self.model.parallel_tools),
            purpose=purpose,
            prompts=self.used,
            job_id=hold.job_id,
            strand_id=self.strand.id,
            max_output=self.window.output,
        )


async def equip(
    hold: Hold, job: JobRow, strand: StrandRow, prompt: str, *own_tools: Tool
) -> Equipped:
    kit = hold.kit
    # A model without tool calling still works: the gateway writes the tools into its text.
    model = await hold.model(strand.model)
    limits = await kit.policy.effective(job.id)
    prices = (await kit.catalogue.known(strand.model)).facts.prices()
    dearer_from = prices.dearer_from if prices else None
    material, kinds = await _at_hand(hold, job.id)
    is_older = DeliverableKind.INTERACTIVE in kinds  # it promised its page beforehand
    makes_pages = prompt in _MAKING and model.makes_pages and not is_older
    guides = _guides(hold, strand.model) if makes_pages else {}
    # Whoever may make a page or a drawing has to look at it, whatever was promised.
    to_see = bool(guides) or worth_seeing((item.name for item in material), kinds)
    sees = may(model.vision)
    to_change = any(item.use == MaterialUse.CHANGE for item in material)
    ctx = ToolContext(
        job_id=job.id,
        strand_id=strand.id,
        role=strand.role,
        limits=limits,
        profile=model.profile,
        step=job.step,
        round=job.round if strand.role == StrandRole.LEAD else strand.round,
        epoch=hold.lease.epoch,
        to_change=to_change,
        to_build=to_change or bool(_BUILT & kinds),
        has_look=any(item.use == MaterialUse.LOOK for item in material),
        to_choose=job.to_choose,
        sees=sees,
        eyes=await _eyes(hold, job, limits) if to_see and not sees else "",
        to_see=to_see,
        guides={name: guide.text for name, guide in guides.items()},
        working=working_size(model, strand.role, dearer_from),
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
    used = [rendered, *guides.values(), *box.prompts]
    if prompt in _MAKING:
        form = _form(hold, strand.model, guides, is_older=is_older, short=prompt == "direct_answer")
        used.append(form)
        rendered = replace(rendered, text=f"{rendered.text}\n\n{form.text}")
    turn = Turn(strand, job.step, box, ctx)
    return Equipped(job, strand, model, rendered, tuple(used), turn, dearer_from)


def _form(
    hold: Hold, model: str, guides: Mapping[str, RenderedPrompt], *, is_older: bool, short: bool
) -> RenderedPrompt:
    """What is said on the form of the result. Most short answers are words, so whoever writes one
    is only told where the rest stands."""
    prompts = hold.kit.prompts
    if is_older:
        return prompts.render("interactive_page", model=model)
    if guides and not short:
        return guides[_FORM]
    may, may_not = (_FORM, "") if guides else ("", "yes")
    return prompts.render("form.words", model=model, guide=may, no_pages=may_not)


def _guides(hold: Hold, model: str) -> dict[str, RenderedPrompt]:
    return {name: hold.kit.prompts.render(each, model=model) for name, each in _GUIDES.items()}


async def without_sight(hold: Hold, agent: Equipped) -> Equipped:
    """The same agent, once its gateway has said that the model takes no pictures."""
    turn = agent.turn
    ctx = replace(turn.ctx, sees=False)
    if ctx.to_see:
        ctx = replace(ctx, eyes=await _eyes(hold, agent.job, ctx.limits))
    names = {name for name, tool in turn.box.by_name.items() if tool.available(ctx)}
    return replace(agent, turn=replace(turn, box=turn.box.only(names), ctx=ctx))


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
        return ref if may((await hold.model(ref)).vision) else ""
    except ModelUnfit:
        return ""


def may(capability: Capability) -> bool:
    return capability.value is not False
