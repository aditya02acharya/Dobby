"""Try a gateway and one of its models, and say in plain words what works.

    python -m dobby.gateway.check                       the usual model of this installation
    python -m dobby.gateway.check --model vendor/name   another model of the same gateway
    python -m dobby.gateway.check --gateway "LiteLLM" --model vendor/name

In Docker: `docker compose exec api python -m dobby.gateway.check`. It uses the gateways set up
in Dobby, with their stored keys, and makes about six tiny calls, which count towards the day's
limit like any other. It ends with status 1 when something a job needs does not work.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable
from dataclasses import dataclass

from dobby.contract import Capability, Gateway, ModelInfo, SpendPurpose
from dobby.core.config import Settings
from dobby.core.errors import DobbyError, NotFound
from dobby.services import Services, build_services

from .types import Finish, ModelCall, ModelTurn

type Say = Callable[[str], None]

_OK, _NO, _NOTE = "works  ", "FAILED ", "note   "


@dataclass(frozen=True)
class Finding:
    works: bool | None  # None: not a failure, but worth knowing
    text: str

    def __str__(self) -> str:
        mark = {True: _OK, False: _NO, None: _NOTE}[self.works]
        return f"{mark} {self.text}"


async def check(
    services: Services, gateway_name: str = "", model_id: str = "", say: Say = print
) -> bool:
    """Whether everything a job needs works. Each finding is said as soon as it is known."""
    findings: list[Finding] = []

    def found(works: bool | None, text: str) -> None:
        findings.append(Finding(works, text))
        say(str(findings[-1]))

    try:
        gateway, ref = await _choose(services, gateway_name, model_id)
        say(f"Checking {ref.partition('/')[2]} at {gateway.name} ({gateway.base_url})")
        gateway = await services.gateways.refresh(gateway.id)
        if gateway.status != "ok":
            found(False, f"Reaching the gateway: {gateway.status_detail}")
            return False
        found(True, _reached(gateway))
        if gateway.sign_in.warning:
            found(None, gateway.sign_in.warning)
        if gateway.status_detail:
            found(None, gateway.status_detail)
        await _try_model(services, ref, found)
    except DobbyError as error:
        found(False, error.message)
    return not any(finding.works is False for finding in findings)


def _reached(gateway: Gateway) -> str:
    if gateway.sign_in.renews or gateway.model_count == 0:
        return gateway.tested or "Nothing was sent to the gateway yet."
    return f"The gateway answers and lists {gateway.model_count} models."


async def _choose(services: Services, gateway_name: str, model_id: str) -> tuple[Gateway, str]:
    """The gateway and the model's reference: those that were named, else the usual ones."""
    gateways = await services.gateways.all()
    usual = (await services.preferences.get()).default_model or ""
    if gateway_name:
        gateway = next((each for each in gateways if each.name == gateway_name), None)
    else:
        gateway = next((each for each in gateways if each.id == usual.partition("/")[0]), None)
        gateway = gateway or (gateways[0] if len(gateways) == 1 else None)
    if gateway is None:
        names = ", ".join(f'"{each.name}"' for each in gateways) or "none: add one under Setup"
        raise NotFound(f"Name the gateway to check with --gateway. Set up: {names}.")
    if not model_id and usual.startswith(f"{gateway.id}/"):
        model_id = usual.partition("/")[2]
    if not model_id:
        raise NotFound(f"Name a model of {gateway.name} with --model, as the gateway calls it.")
    async with services.database.session() as session:
        return gateway, await services.models.ensure(session, gateway.id, model_id)


async def _try_model(
    services: Services, ref: str, found: Callable[[bool | None, str], None]
) -> None:
    before = await services.models.get(ref)
    listed = any(
        each.ref == ref for each in await services.models.find(gateway_id=before.gateway_id)
    )
    if not listed:
        found(None, f"The gateway does not list {before.model_id}. It is tried all the same.")

    pieces: list[str] = []

    async def heard(text: str) -> None:
        pieces.append(text)

    call = ModelCall(
        model_ref=ref,
        messages=[{"role": "user", "content": "Count from one to five in words."}],
        purpose=SpendPurpose.PROBE,
        prompts=(),
        max_output=1_024,
    )
    turn = await services.model_client.complete(call, heard)
    found(*_answer(turn))
    if len(pieces) > 1:
        found(True, f"Streaming: the answer arrived in {len(pieces)} pieces.")
    else:
        found(None, "Streaming: the answer arrived in one piece, so drafts will not appear live.")
    found(*_usage(turn, before))

    after = await services.probe.run(ref)
    found(
        *_ability(
            after.tools,
            "Tool calling",
            "Jobs need it; Dobby falls back to tools "
            "described in the text, which is less reliable.",
        )
    )
    found(
        *_ability(
            after.parallel_tools,
            "Several tool calls in one step",
            "It works one call at a time, which is slower and nothing worse.",
            needed=False,
        )
    )
    found(
        *_ability(
            after.structured_output,
            "Answers in a given JSON schema",
            "Dobby asks in another way and checks the answer itself.",
            needed=False,
        )
    )
    for note in after.probe_notes:
        found(None, note)
    window = f"{after.context_tokens:,} tokens" if after.context_tokens else "not known"
    found(None, f"Context window: {window}. Instructions for it: {after.profile}.")


def _answer(turn: ModelTurn) -> tuple[bool, str]:
    if said := " ".join(turn.text.split()):
        return True, f"A short answer: “{said[:80]}”"
    if turn.finish == Finish.LENGTH:
        return False, (
            "A short answer: none came. The model used all the room for its answer before it said "
            "a word, probably for thinking."
        )
    return False, "A short answer: it came back empty."


def _usage(turn: ModelTurn, model: ModelInfo) -> tuple[bool | None, str]:
    priced = model.input_usd_per_million is not None and model.output_usd_per_million is not None
    if not turn.usage.reported:
        return None, (
            "Usage: the gateway reports no token counts, so each call counts at the most it "
            "could have cost."
        )
    counts = f"{turn.usage.input_tokens} tokens in, {turn.usage.output_tokens} out"
    if turn.usage.cost_usd is not None:
        return True, f"Usage and cost: {counts}; the gateway reports ${turn.usage.cost_usd} itself."
    if priced:
        price = f"${model.input_usd_per_million} in and ${model.output_usd_per_million} out"
        return True, (
            f"Usage: {counts}. Cost is worked out from the price: {price} per million tokens "
            f"({model.price_provenance})."
        )
    return None, (
        f"Usage: {counts}. No price is known, so costs are unknown: enter the price under Setup, "
        "Models, before you rely on a budget."
    )


def _ability(
    ability: Capability, name: str, otherwise: str, *, needed: bool = True
) -> tuple[bool | None, str]:
    if ability.value:
        return True, f"{name}."
    if ability.value is None:
        return None, f"{name}: could not be tried."
    return (False if needed else None), f"{name}: not available. {otherwise}"


async def _run(arguments: argparse.Namespace) -> bool:
    services = build_services(Settings())
    try:
        return await check(services, arguments.gateway, arguments.model)
    finally:
        await services.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m dobby.gateway.check", description=(__doc__ or "").partition("\n")[0]
    )
    parser.add_argument("--gateway", default="", help="its name under Setup; default: the usual")
    parser.add_argument("--model", default="", help="as the gateway names it; default: the usual")
    sys.exit(0 if asyncio.run(_run(parser.parse_args())) else 1)


if __name__ == "__main__":
    main()
