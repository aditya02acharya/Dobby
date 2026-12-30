"""Which models a job may use, and what changing from one to another means."""

from decimal import Decimal

from dobby.contract import Capability, Limits, ModelInfo, Settings
from dobby.core.errors import Conflict, DobbyError, Invalid
from dobby.gateway.registry import ModelRegistry

_ABILITIES = {
    "tools": "use tools",
    "vision": "look at pictures",
    "structured_output": "answer in a fixed structure",
    "reasoning": "reason before it answers",
}


class ModelNeeded(Conflict):
    """Nothing can start until a person chooses a model."""

    code = "model_needed"


class ModelChoices:
    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    async def default_or(
        self, ref: str | None, settings: Settings, limits: Limits | None = None
    ) -> str:
        chosen = ref or settings.default_model
        if chosen is None:
            raise ModelNeeded("Dobby has no model to work with yet. Add a gateway and choose one.")
        await self.require_usable(chosen, settings, limits)
        return chosen

    async def require_usable(
        self, ref: str, settings: Settings, limits: Limits | None = None
    ) -> ModelInfo:
        """The model, if it exists, is switched on and every limit permits it."""
        try:
            model = await self._registry.get(ref)
        except DobbyError as error:
            raise Invalid(
                f"The model {ref} is not offered by any gateway here. Choose another.",
                problems=[{"field": "model", "problem": error.message}],
            ) from error
        if not model.enabled:
            raise Invalid(f"{model.name} is switched off. Switch it on, or choose another model.")
        for who, allowed in (
            ("The organisation does", settings.organisation.allowed_models),
            ("The limits of this job do", limits.allowed_models if limits else []),
        ):
            if allowed and ref not in allowed:
                raise Invalid(f"{who} not permit {model.name}. Choose another model.")
        return model

    async def differences(self, before: str, after: str) -> list[str]:
        """What changing models means for cost, privacy and quality, in sentences.

        Used when a person changes the model, and before the engine asks to change it.
        """
        try:
            old, new = await self._registry.get(before), await self._registry.get(after)
        except DobbyError:
            return [f"Nothing is known about {before} any more, so the two cannot be compared."]
        sentences = [_price(old, new), _privacy(old, new), _context(old, new)]
        sentences += [_ability(old, new, name, words) for name, words in _ABILITIES.items()]
        return [sentence for sentence in sentences if sentence]


def _price(old: ModelInfo, new: ModelInfo) -> str:
    before, after = _typical_price(old), _typical_price(new)
    if after is None:
        return f"The price of {new.name} is not known."
    if before is None:
        return f"The price of {old.name} is not known, so the costs cannot be compared."
    if before == after:
        return ""
    if before == 0 or after == 0:
        return f"{new.name} is free." if after == 0 else f"{old.name} is free and this is not."
    dearer = after > before
    ratio = after / before if dearer else before / after
    if ratio < Decimal("1.1"):
        return ""
    words = "more" if dearer else "less"
    return f"{new.name} costs about {ratio:.1f} times {words} for the same text."


def _typical_price(model: ModelInfo) -> Decimal | None:
    """For four tokens read and one written, which is common for an agent."""
    if model.input_usd_per_million is None or model.output_usd_per_million is None:
        return None
    return (model.input_usd_per_million * 4 + model.output_usd_per_million) / 5


def _privacy(old: ModelInfo, new: ModelInfo) -> str:
    if old.gateway_id == new.gateway_id:
        return ""
    return f"The material will go to {new.gateway_name} instead of {old.gateway_name}."


def _context(old: ModelInfo, new: ModelInfo) -> str:
    if not old.context_tokens or not new.context_tokens:
        return ""
    if new.context_tokens * 2 > old.context_tokens:
        return ""
    return (
        f"{new.name} can keep about {new.context_tokens // 1000},000 tokens in view, where "
        f"{old.name} keeps {old.context_tokens // 1000},000. Long material will be read in parts."
    )


def _ability(old: ModelInfo, new: ModelInfo, name: str, words: str) -> str:
    before: Capability = getattr(old, name)
    after: Capability = getattr(new, name)
    if before.value == after.value or before.value is None:
        return ""
    if after.value is None:
        return f"Whether {new.name} can {words} is not known."
    if after.value:
        return f"{new.name} can {words}, which {old.name} cannot."
    return f"{new.name} cannot {words}, which {old.name} can."
