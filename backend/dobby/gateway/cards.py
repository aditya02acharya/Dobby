"""Reading what gateways publish about their models. Each has its own words for the same things.

A card is read by the fields it has and not by who sent it, because gateways copy each other.
Whatever is missing or makes no sense is left out, so that it shows as unknown.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from dobby.budget.prices import read_price

from .facts import Field

type Card = dict[str, Any]

# $10,000 per million tokens. Above that, somebody published a price per million as one per token.
_ABSURD_PRICE = Decimal("0.01")

# Models that cannot hold a conversation, for lists that give nothing but names.
_OTHER_PURPOSE = re.compile(
    r"(^|[-_/.:])(embed(ding)?s?|rerank(er)?|tts|whisper|transcribe|moderation|asr|ocr)($|[-_/.:\d])"
)

# What LiteLLM calls the prices, by OpenRouter's names.
_LITELLM = {
    "prompt": "input_cost_per_token",
    "completion": "output_cost_per_token",
    "input_cache_read": "cache_read_input_token_cost",
    "input_cache_write": "cache_creation_input_token_cost",
}
_OWN_SERVERS = ("ollama", "lm_studio", "vllm", "llamafile", "lemonade", "docker_model_runner")

_KNOWN_TAGS = {"tool-use", "vision", "reasoning"}


@dataclass(frozen=True)
class ListedModel:
    id: str
    name: str
    facts: dict[Field, Any]
    raw: Card
    family: str = ""


def read_cards(cards: Iterable[object]) -> list[ListedModel]:
    """The usual `/models` list. The last of several cards with one id wins."""
    found: dict[str, ListedModel] = {}
    for card in cards:
        if isinstance(card, dict) and (model := _read_card(card)):
            found[model.id] = model
    return list(found.values())


def _read_card(card: Card) -> ListedModel | None:
    model_id = card.get("id")
    if not isinstance(model_id, str) or not model_id:
        return None
    outputs = _dict(card, "architecture").get("output_modalities")
    if isinstance(outputs, list) and "text" not in outputs:
        return None
    if card.get("type") not in (None, "language", "chat", "model", "llm", "text", "vlm"):
        return None  # Vercel and Together name the kind of model
    if _OTHER_PURPOSE.search(model_id.lower()):
        return None
    if _dict(card, "capabilities").get("completion_chat") is False:
        return None  # Mistral
    facts = _sizes(card) | _prices(card) | _abilities(card) | _capabilities(card)
    name = card.get("name") or card.get("display_name") or model_id
    return ListedModel(model_id, str(name), facts, card, family_of(model_id))


def family_of(model_id: str) -> str:
    """The maker, where the id names it. Reviews prefer a model of another family."""
    maker, slash, _ = model_id.partition("/")
    return maker.lstrip("~") if slash else ""


def _sizes(card: Card) -> dict[Field, Any]:
    top = _dict(card, "top_provider")
    windows = [
        _count(card.get("context_length")),
        _count(top.get("context_length")),
        _count(card.get("context_window")),
        _count(card.get("max_model_len")),  # vLLM
        _count(card.get("max_context_length")),
        _count(card.get("max_input_tokens")),
    ]
    outputs = [
        _count(top.get("max_completion_tokens")),
        _count(card.get("max_completion_tokens")),
        _count(card.get("max_output_tokens")),
        _count(card.get("max_tokens")),
    ]
    return _present(
        {
            Field.CONTEXT: min((w for w in windows if w), default=None),
            Field.MAX_OUTPUT: min((o for o in outputs if o), default=None),
        }
    )


def _prices(card: Card) -> dict[Field, Any]:
    pricing = _dict(card, "pricing")
    incoming, outgoing = pricing.get("prompt"), pricing.get("completion")
    if incoming is None and isinstance(pricing.get("input"), str):
        # As text these are per token. As numbers they are per million on some gateways.
        incoming, outgoing = pricing["input"], pricing.get("output")
    facts = {
        Field.INPUT_USD: per_token(incoming),
        Field.OUTPUT_USD: per_token(outgoing),
        Field.CACHED_USD: per_token(pricing.get("input_cache_read")),
        Field.CACHE_WRITE_USD: per_token(pricing.get("input_cache_write")),
        Field.REQUEST_USD: _text(read_price(pricing.get("request"))),
    }
    if facts[Field.INPUT_USD] is None or facts[Field.OUTPUT_USD] is None:
        return {}
    if tiers := [tier for tier in _list(pricing, "overrides") if isinstance(tier, dict)]:
        facts[Field.PRICE_TIERS] = tiers
    return _present(facts)


def _abilities(card: Card) -> dict[Field, Any]:
    facts: dict[Field, Any] = {}
    inputs = _dict(card, "architecture").get("input_modalities")
    if isinstance(inputs, list):
        facts[Field.VISION] = "image" in inputs
    supported = card.get("supported_parameters")
    if isinstance(supported, list) and supported:
        facts |= {
            Field.TOOLS: "tools" in supported,
            Field.TOOL_CHOICE: "tool_choice" in supported,
            Field.PARALLEL_TOOLS: "parallel_tool_calls" in supported,
            Field.SCHEMA: "structured_outputs" in supported,
            Field.JSON_MODE: "response_format" in supported,
            Field.REASONING: "reasoning" in supported or "reasoning_effort" in supported,
            Field.TEMPERATURE: "temperature" in supported,
        }
    tags = card.get("tags")
    if isinstance(tags, list) and _KNOWN_TAGS.intersection(map(str, tags)):  # Vercel
        facts |= {
            Field.TOOLS: "tool-use" in tags,
            Field.VISION: "vision" in tags,
            Field.REASONING: "reasoning" in tags,
        }
    endpoints = card.get("endpoints")
    if isinstance(endpoints, list) and endpoints:
        paths = " ".join(str(path) for path in endpoints)
        if "responses" in paths and "chat/completions" not in paths:
            facts[Field.WIRE] = "responses"
    return facts


def _capabilities(card: Card) -> dict[Field, Any]:
    """Anthropic says {"supported": true} for each, and Mistral says true."""
    stated = _dict(card, "capabilities")

    def can(name: str) -> bool | None:
        value = stated.get(name)
        value = value.get("supported") if isinstance(value, dict) else value
        return value if isinstance(value, bool) else None

    facts: dict[Field, Any] = {
        Field.TOOLS: can("function_calling"),
        Field.VISION: _first(can("image_input"), can("vision")),
        Field.SCHEMA: can("structured_outputs"),
        Field.REASONING: _first(can("thinking"), can("reasoning")),
        Field.EFFORT: can("effort"),
    }
    kinds = _dict(_dict(stated, "thinking"), "types")
    if adaptive := _dict(kinds, "adaptive"):
        facts[Field.THINKING] = "adaptive" if adaptive.get("supported") is True else "none"
    return _present(facts)


def _first(*values: bool | None) -> bool | None:
    return next((value for value in values if value is not None), None)


def read_price_list_entry(entry: Card) -> dict[Field, Any]:
    """One model as LiteLLM describes it, in its public price list and in `/model/info`."""
    facts = _present(
        {
            Field.CONTEXT: _count(entry.get("max_input_tokens")),
            Field.MAX_OUTPUT: _count(entry.get("max_output_tokens")),
            Field.TOOLS: entry.get("supports_function_calling"),
            Field.TOOL_CHOICE: entry.get("supports_tool_choice"),
            Field.PARALLEL_TOOLS: entry.get("supports_parallel_function_calling"),
            Field.SCHEMA: entry.get("supports_response_schema"),
            Field.VISION: entry.get("supports_vision"),
            Field.REASONING: entry.get("supports_reasoning"),
        }
    )
    if entry.get("mode") == "responses":
        facts[Field.WIRE] = "responses"
    if entry.get("supports_forced_tool_use") is False:
        facts[Field.TOOL_CHOICE] = False
    if entry.get("supports_adaptive_thinking") is True:
        facts[Field.THINKING] = "adaptive"
    prices = {name: per_token(entry.get(own)) for name, own in _LITELLM.items()}
    incoming, outgoing = prices["prompt"], prices["completion"]
    if incoming is None or outgoing is None:
        return facts
    if Decimal(incoming) == Decimal(outgoing) == 0 and not _is_own_server(entry):
        return facts  # LiteLLM says zero when it does not know
    return facts | _present(
        {
            Field.INPUT_USD: incoming,
            Field.OUTPUT_USD: outgoing,
            Field.CACHED_USD: prices["input_cache_read"],
            Field.CACHE_WRITE_USD: prices["input_cache_write"],
            Field.PRICE_TIERS: _long_input_prices(entry) or None,
        }
    )


def _is_own_server(entry: Card) -> bool:
    return any(name in str(entry.get("litellm_provider")) for name in _OWN_SERVERS)


def _long_input_prices(entry: Card) -> list[dict[str, Any]]:
    """In the form OpenRouter gives them."""
    tiers = []
    for name in entry:
        if match := re.fullmatch(r"input_cost_per_token(_above_(\d+)k_tokens)", name):
            ending, start = match.groups()
            tier = {key: per_token(entry.get(f"{own}{ending}")) for key, own in _LITELLM.items()}
            tiers.append({"min_prompt_tokens": int(start) * 1000, **tier})
    return tiers


def per_token(value: object) -> str | None:
    """A price as text, or None when it is unknown or cannot be a price for one token."""
    price = read_price(value)
    return None if price is None or price > _ABSURD_PRICE else _text(price)


def _text(price: Decimal | None) -> str | None:
    return None if price is None else format(price, "f")


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _dict(card: Card, name: str) -> Card:
    value = card.get(name)
    return value if isinstance(value, dict) else {}


def _list(card: Card, name: str) -> list[Any]:
    value = card.get(name)
    return value if isinstance(value, list) else []


def _present(facts: dict[Field, Any]) -> dict[Field, Any]:
    return {field: value for field, value in facts.items() if value is not None}
