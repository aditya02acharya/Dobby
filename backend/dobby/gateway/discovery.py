"""Asking a gateway which models it has, and what it knows about them."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from .addresses import endpoint, host_of, root_of, with_version
from .cards import Card, ListedModel, family_of, read_cards, read_price_list_entry
from .facts import Field
from .failures import RequestFailed
from .preset import Listing, Preset
from .sign_in.aws import service_and_region
from .transport import Connection, Transport

_PRICE_LIST = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
)
_MOST_LOCAL_MODELS = 100  # asked one by one
_ADD_BY_NAME = "Add the models you use by name under Models"


@dataclass(frozen=True)
class Discovery:
    base_url: str  # corrected, when the one given lacked a part
    models: list[ListedModel]
    catalog: dict[str, dict[Field, Any]]  # by model id, from sources other than the gateway
    remark: str = ""


async def discover(
    transport: Transport, connection: Connection, known: Sequence[str] = ()
) -> Discovery:
    """Raises RequestFailed when the gateway cannot be used.

    `known` are models it has or had, some of them named by a person. They get prices too.
    """
    preset = connection.preset
    if preset.listing == Listing.NONE:
        await connection.sign_in.ready()  # all that can be tried without paying for an answer
        catalog, remark = await _from_elsewhere(transport, connection, known)
        nobody = f"It lists no models. {_ADD_BY_NAME}. The first call will show whether they work."
        return Discovery(connection.base_url, [], catalog, " ".join(filter(None, (nobody, remark))))
    connection, listing = await _list(transport, connection)
    if preset.routes_providers:
        await _check_key(transport, connection)
    models = [_named(model, preset) for model in read_cards(_cards_in(listing))]
    if preset.listing == Listing.ONLY_A_TEST:
        models = []
    models = await _with_own_details(transport, connection, models)
    names = list(dict.fromkeys([*(model.id for model in models), *known]))
    catalog, remark = await _from_elsewhere(transport, connection, names)
    if preset.listing == Listing.ONLY_A_TEST:
        only = f"It does not say which models you have deployed. {_ADD_BY_NAME} of the deployment."
        remark = " ".join(filter(None, (only, remark)))
    elif not models:
        remark = "It answers, but it lists no models. Add one by its name under Models."
    return Discovery(connection.base_url, models, catalog, remark)


def _named(model: ListedModel, preset: Preset) -> ListedModel:
    """Without what the list puts before the name, and with its maker."""
    short = model.id.removeprefix(preset.id_prefix)
    name = short if model.name == model.id else model.name
    # On Bedrock the maker stands before a dot: anthropic.claude-…, openai.gpt-…
    before = short.partition(".")[0] if preset.aws_service and "." in short else ""
    return replace(model, id=short, name=name, family=family_of(short) or preset.maker or before)


async def _check_key(transport: Transport, connection: Connection) -> None:
    """The model list is public here, so only this shows whether the key works."""
    try:
        await transport.get(connection, endpoint(connection.base_url, "/key"))
    except RequestFailed as failure:
        if failure.status != 404:  # something in between that passes on only the usual paths
            raise


async def _list(transport: Transport, connection: Connection) -> tuple[Connection, Any]:
    preset = connection.preset
    url = endpoint(connection.base_url, "/models")
    if preset.list_query:
        url += f"{'&' if '?' in url else '?'}{preset.list_query}"
    try:
        return connection, await transport.get(connection, url)
    except RequestFailed as failure:
        if failure.status == 404 and preset.price_lists and _is_at_home(connection):
            return connection, []  # the address is right, so there is just no list
        longer = with_version(connection.base_url)
        if failure.status != 404 or longer is None:
            raise
        connection = replace(connection, base_url=longer)
        try:
            return connection, await transport.get(connection, endpoint(longer, "/models"))
        except RequestFailed:
            raise failure from None  # the address as the person wrote it


def _is_at_home(connection: Connection) -> bool:
    return host_of(connection.base_url) == host_of(connection.preset.base_url)


def _cards_in(listing: object) -> list[object]:
    """Most wrap the list in "data", and some do not."""
    if isinstance(listing, dict):
        listing = listing.get("data") or listing.get("models")
    return listing if isinstance(listing, list) else []


async def _with_own_details(
    transport: Transport, connection: Connection, models: list[ListedModel]
) -> list[ListedModel]:
    """What some servers tell only through an API of their own. It is not worth failing for."""
    readers = {
        "litellm": _litellm_details,
        "lmstudio": _lmstudio_details,
        "ollama": _ollama_details,
    }
    read = readers.get(connection.preset.key)
    if read is None or not models:
        return models
    try:
        details = await read(transport, connection, models)
    except RequestFailed:
        return models
    return [replace(m, facts=m.facts | details.get(m.id, {})) for m in models]


async def _litellm_details(
    transport: Transport, connection: Connection, _: list[ListedModel]
) -> dict[str, dict[Field, Any]]:
    answer = await transport.get(connection, f"{root_of(connection.base_url)}/model/info")
    details: dict[str, dict[Field, Any]] = {}
    for entry in _objects(answer, "data"):
        facts = read_price_list_entry(_object(entry, "model_info"))
        name = str(entry.get("model_name"))
        # One name may stand for several deployments. Assume the dearest of them.
        rival = details.get(name)
        if rival is None or _price(facts) > _price(rival):
            details[name] = facts
    return details


async def _lmstudio_details(
    transport: Transport, connection: Connection, _: list[ListedModel]
) -> dict[str, dict[Field, Any]]:
    answer = await transport.get(connection, f"{root_of(connection.base_url)}/api/v1/models")
    details = {}
    for model in _objects(answer, "models"):
        abilities = _object(model, "capabilities")
        loaded = [_object(each, "config") for each in _objects(model, "loaded_instances")]
        windows = [config.get("context_length") for config in loaded]
        window = min((w for w in windows if isinstance(w, int)), default=None)
        details[str(model.get("key"))] = {
            field: value
            for field, value in {
                Field.CONTEXT: window or model.get("max_context_length"),
                Field.TOOLS: abilities.get("trained_for_tool_use"),
                Field.VISION: abilities.get("vision"),
                Field.REASONING: None if "reasoning" not in abilities else True,
            }.items()
            if value is not None
        }
    return details


async def _ollama_details(
    transport: Transport, connection: Connection, models: list[ListedModel]
) -> dict[str, dict[Field, Any]]:
    """Only a loaded model tells how much it really reads, which is less than it was trained for."""
    root = root_of(connection.base_url)
    running = await transport.get(connection, f"{root}/api/ps")
    windows = {m.get("model"): m.get("context_length") for m in _objects(running, "models")}
    details: dict[str, dict[Field, Any]] = {}
    for model in models[:_MOST_LOCAL_MODELS]:
        about = await transport.get(connection, f"{root}/api/show", {"model": model.id})
        abilities = about.get("capabilities") if isinstance(about, dict) else None
        # Its OpenAI API takes `tool_choice` and does nothing with it, as its documentation says.
        facts: dict[Field, Any] = {Field.TOOL_CHOICE: False}
        if isinstance(abilities, list):
            facts |= {
                Field.TOOLS: "tools" in abilities,
                Field.VISION: "vision" in abilities,
                Field.REASONING: "thinking" in abilities,
            }
        if isinstance(window := windows.get(model.id), int):
            facts[Field.CONTEXT] = window
        details[model.id] = facts
    return details


async def _from_elsewhere(
    transport: Transport, connection: Connection, names: Sequence[str]
) -> tuple[dict[str, dict[Field, Any]], str]:
    """Prices for gateways that do not publish their own."""
    preset = connection.preset
    if preset.is_local:
        free = {Field.INPUT_USD: "0", Field.OUTPUT_USD: "0"}
        # Ollama lists models that it runs on its maker's servers among the others.
        return {name: free for name in names if not name.endswith(("-cloud", ":cloud"))}, ""
    if not preset.price_lists or not names:
        return {}, ""
    try:
        entries = await transport.get_public(_PRICE_LIST)
    except RequestFailed:
        entries = None
    if not isinstance(entries, dict):
        return {}, "The public price list could not be read, so enter the prices under Models."
    catalog = {}
    region = service_and_region(connection.base_url)[1]
    for name in names:
        known = (entries.get(key) for key in _price_list_keys(preset, region, name))
        entry = next((each for each in known if _is_of(preset, each)), None)
        if isinstance(entry, dict):
            catalog[name] = read_price_list_entry(entry)
    return catalog, ""


def _price_list_keys(preset: Preset, region: str, name: str) -> Iterable[str]:
    """How the public price list may call a model, the most exact first."""
    short = name.removeprefix(preset.price_prefix)
    if region:
        yield from (f"{each}/{region}/{short}" for each in preset.price_lists)
    yield short
    yield from (f"{each}/{short}" for each in preset.price_lists)


def _is_of(preset: Preset, entry: object) -> bool:
    """Whether it is this provider's price, or that of a part of it: "vertex_ai-qwen_models"."""
    provider = entry.get("litellm_provider") if isinstance(entry, dict) else None
    return isinstance(provider, str) and any(
        provider == each or provider.startswith(f"{each}-") for each in preset.price_lists
    )


def generation_url(connection: Connection, generation_id: str) -> str:
    """Where a gateway that routes providers tells what one call cost."""
    asked = urlsplit(endpoint(connection.base_url, "/generation"))
    query = "&".join(filter(None, [asked.query, f"id={quote(generation_id, safe='')}"]))
    return urlunsplit(asked._replace(query=query))


def _price(facts: dict[Field, Any]) -> float:
    """Unknown counts as the dearest."""
    return float(facts.get(Field.OUTPUT_USD, "inf"))


def _objects(value: object, name: str) -> list[Card]:
    items = value.get(name) if isinstance(value, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _object(value: Card, name: str) -> Card:
    item = value.get(name)
    return item if isinstance(item, dict) else {}
