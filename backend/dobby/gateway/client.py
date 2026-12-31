"""The only way to call a model."""

import asyncio
import random
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from dobby.budget.ledger import LONGEST_CALL
from dobby.budget.prices import read_price
from dobby.contract import Limits
from dobby.core.clock import Clock
from dobby.prompts.registry import Prompts

from . import admission, structured
from .admission import Admission
from .answer import Answer
from .chat import ChatReader
from .errors import (
    ContextOverflow,
    Feature,
    ImagesUnsupported,
    InvalidAnswer,
    ModelInterrupted,
)
from .explanations import explain
from .facts import Field
from .failures import RequestFailed, from_body
from .gateways import Gateways
from .hiding import Hiding
from .journal import Journal
from .messages import MessagesReader
from .payments import Payments
from .plan import LEAST_OUTPUT, Plan, lessons_of, make_plan
from .registry import KnownModel, ModelRegistry
from .rejections import FeatureRejected, find_rejection, has_images
from .request import write_request
from .responses import ResponsesReader
from .structured import Problem, StructuredAnswer
from .tokens import least_tokens, request_tokens
from .transport import Connection, Transport
from .turns import call_in_text, make_turn, visible
from .types import Finish, ModelCall, ModelTurn, OnCall, OnText

_ATTEMPTS = 4
_LONGEST_WAIT = 60.0  # when a gateway asks for more, the caller decides whether to wait
type Reader = ChatReader | ResponsesReader | MessagesReader
_READERS: dict[str, type[ChatReader | ResponsesReader | MessagesReader]] = {
    "chat": ChatReader,
    "responses": ResponsesReader,
    "messages": MessagesReader,
}
_CALL_SECONDS = LONGEST_CALL.total_seconds() - 300


@dataclass(frozen=True)
class _Target:
    model: KnownModel
    connection: Connection
    limits: Limits


class ModelClient:
    def __init__(
        self,
        transport: Transport,
        gateways: Gateways,
        registry: ModelRegistry,
        admission: Admission,
        payments: Payments,
        journal: Journal,
        hiding: Hiding,
        prompts: Prompts,
        clock: Clock,
    ) -> None:
        self._transport = transport
        self._gateways = gateways
        self._registry = registry
        self._admission = admission
        self._payments = payments
        self._journal = journal
        self._hiding = hiding
        self._prompts = prompts
        self._clock = clock

    async def complete(
        self, call: ModelCall, on_text: OnText | None = None, on_call: OnCall | None = None
    ) -> ModelTurn:
        """One turn of the model, with its cost reserved before and settled after.

        Passing problems are waited out while nothing of the answer has arrived. What remains is
        raised as one of `gateway.errors`, or as `BudgetExceeded` or `PriceUnknown`. Cancelling
        closes the connection and settles what was used.
        """
        target = await self._target(call)
        plan = make_plan(call, target.model.facts, target.connection.preset)
        turn, _ = await self._answer(call, target, plan, on_text, on_call)
        return turn

    async def structured[T: BaseModel](self, call: ModelCall, schema: type[T]) -> T:
        """An answer that fits `schema`, by whichever way the model manages. Uses no tools.

        Raises InvalidAnswer when it still does not fit after one repair.
        """
        return (await self.structured_answer(call, schema)).value

    async def structured_answer[T: BaseModel](
        self, call: ModelCall, schema: type[T]
    ) -> StructuredAnswer[T]:
        """The same, with the turn it came from and how it was obtained."""
        call = asked = replace(call, tools=[], tool_choice="auto")
        target = await self._target(call)
        shape = structured.shape_of(schema)
        plan = make_plan(call, target.model.facts, target.connection.preset, shape)
        repaired = False
        while True:
            try:
                turn, plan = await self._answer(asked, target, plan, None, retry=repaired)
            except ModelInterrupted:
                if repaired:
                    raise
                repaired = True
                continue
            found = structured.read(turn, schema)
            if not isinstance(found, Problem):
                return StructuredAnswer(found, turn, plan.rung or structured.Rung.PROMPT, repaired)
            declined = turn.finish in (Finish.REFUSAL, Finish.CONTENT_FILTER)
            if repaired or declined:
                raise InvalidAnswer(
                    f"{target.model.name} did not give a usable answer. {found.text}",
                    reason=found.reason,
                    text=turn.text,
                )
            if turn.finish == Finish.LENGTH:
                plan = self._with_more_room(plan, target)
            elif not found.has_json and plan.rung in (
                structured.Rung.STRICT,
                structured.Rung.LOOSE,
            ):
                lesson = "It answered in plain words although a JSON schema was given."
                await self._registry.learn(call.model_ref, {Field.SCHEMA: False}, lesson)
            asked = structured.repair(call, plan, turn, found)
            repaired = True

    async def _target(self, call: ModelCall) -> _Target:
        model = await self._registry.known(call.model_ref)
        connection = await self._gateways.connection(model.gateway_id)
        limits = await self._admission.limits_for(call.job_id)
        admission.check(model, connection, limits, call.purpose)
        if model.facts.get(Field.VISION) is False and has_images(call.messages):
            raise ImagesUnsupported(_no_images(model))
        return _Target(model, connection, limits)

    async def _answer(
        self,
        call: ModelCall,
        target: _Target,
        plan: Plan,
        on_text: OnText | None,
        on_call: OnCall | None = None,
        *,
        retry: bool = False,
    ) -> tuple[ModelTurn, Plan]:
        """Ask until there is an answer, changing the request where the gateway refuses it."""
        if call.job_id is not None:
            await self._prompts.record(call.job_id, *call.prompts)
        notes: list[str] = []
        failures, started_at = 0, self._clock.monotonic()
        guess: tuple[FeatureRejected, Plan] | None = None
        while True:
            try:
                answer, plan = await self._attempt(
                    call, target, plan, on_text, on_call, notes, retry=retry
                )
                break
            except FeatureRejected as rejection:
                guess = (rejection, plan) if rejection.guessed else guess
                plan = await self._adapt(call, target, plan, rejection, notes)
            except RequestFailed as failure:
                failures += 1
                await self._wait_or_raise(target, failure, failures)
            retry = True
        if guess:  # leaving out this part helped, and not the ones tried before it
            await self._learn(call, *guess)
        await self._gateways.note_success(target.connection)
        notes += await self._journal.note_served(call, target.model, answer)
        turn = make_turn(answer, call, plan, tuple(notes))
        seconds = self._clock.monotonic() - started_at
        await self._journal.called(call, turn, plan.wire, seconds=seconds, failures=failures)
        return turn, plan

    async def _attempt(
        self,
        call: ModelCall,
        target: _Target,
        plan: Plan,
        on_text: OnText | None,
        on_call: OnCall | None,
        notes: list[str],
        *,
        retry: bool,
    ) -> tuple[Answer, Plan]:
        """One request: reserve, send, read, settle. Raises RequestFailed or FeatureRejected."""
        call = await self._hiding.of(call)  # the one place that everything sent goes through
        body = write_request(call, plan, target.connection, target.limits).body
        size = request_tokens(body)
        plan = _fit_context(plan, target.model, body, size)
        prices = target.model.facts.prices()
        output, reservation = await self._payments.reserve(
            call, size, plan.max_output, prices, retry=retry
        )
        if output < plan.max_output:
            notes.append(f"Limited to {output:,} tokens by what is left of the budget.")
        plan = replace(plan, max_output=output)
        outgoing = write_request(call, plan, target.connection, target.limits)
        reader = _READERS[plan.wire]()
        failure: RequestFailed | None = None
        in_header: Decimal | None = None
        try:
            async with (
                asyncio.timeout(_CALL_SECONDS),
                self._transport.post(target.connection, outgoing) as reply,
            ):
                in_header = read_price(reply.headers.get("x-litellm-response-cost"))
                await _follow(reply.chunks, reader, plan, on_text, on_call)
                reader.answer.stream_closed = reply.ending.announced
        except RequestFailed as problem:
            failure = problem
        except TimeoutError:
            failure = RequestFailed("It took longer than any answer may take.", started=True)
        finally:
            answer = reader.close()
            failure = failure or _hidden_failure(answer)
            if failure:
                failure.started = failure.started and _has_output(answer)
            cost_nothing = failure is not None and failure.cost_nothing
            await self._payments.settle(reservation, answer, in_header, cost_nothing=cost_nothing)
        if failure is None:
            return answer, plan
        failure.partial = answer.text
        failure.hide(*target.connection.secrets())
        raise find_rejection(failure, outgoing.wire, outgoing.body) or failure

    async def _adapt(
        self,
        call: ModelCall,
        target: _Target,
        plan: Plan,
        rejection: FeatureRejected,
        notes: list[str],
    ) -> Plan:
        """The request without the refused part. What was learned holds for the next calls too."""
        said = rejection.failure.message
        if not rejection.guessed:
            await self._learn(call, rejection, plan)
        if rejection.feature == Feature.VISION:
            raise ImagesUnsupported(_no_images(target.model)) from rejection
        changed = plan.without(rejection)
        if changed is None:
            raise await self._explained(target, rejection.failure) from rejection
        notes += await self._journal.adapted(call, target.model, rejection.feature, said)
        return changed

    async def _learn(self, call: ModelCall, rejection: FeatureRejected, plan: Plan) -> None:
        if lessons := lessons_of(rejection, plan):
            await self._registry.learn(call.model_ref, lessons, rejection.failure.message)

    async def _wait_or_raise(self, target: _Target, failure: RequestFailed, count: int) -> None:
        asked = failure.retry_after or 0.0
        give_up = count >= _ATTEMPTS or asked > _LONGEST_WAIT
        if give_up or failure.started or not failure.is_passing:
            raise await self._explained(target, failure) from failure
        # Spread out, so that agents that were refused together do not come back together.
        usual = 2.0 ** (count - 1)
        await self._clock.sleep(max(asked, usual) + random.uniform(0, usual / 2))  # noqa: S311

    async def _explained(self, target: _Target, failure: RequestFailed) -> Exception:
        connection = target.connection
        error = explain(
            failure,
            gateway=connection.name,
            base_url=connection.base_url,
            model=target.model.name,
            refusal=connection.sign_in.refusal(connection.name),
        )
        await self._gateways.note_failure(connection, error)
        return error

    def _with_more_room(self, plan: Plan, target: _Target) -> Plan:
        limit = target.model.facts.get(Field.MAX_OUTPUT)
        doubled = plan.max_output * 2
        return replace(plan, max_output=min(doubled, limit) if limit else doubled)


def _fit_context(plan: Plan, model: KnownModel, body: dict[str, Any], size: int) -> Plan:
    """Leave the answer only the room there is. Some gateways count it against the context."""
    window = model.facts.get(Field.CONTEXT)
    if not window:
        return plan
    if least_tokens(body) > window:
        # Some servers would silently drop the beginning, which has the instructions.
        raise ContextOverflow(
            f"The conversation is too long for {model.name}, which reads at most {window:,} tokens."
        )
    return replace(plan, max_output=min(plan.max_output, max(window - size, LEAST_OUTPUT)))


async def _follow(
    chunks: AsyncIterator[dict[str, Any]],
    reader: Reader,
    plan: Plan,
    on_text: OnText | None,
    on_call: OnCall | None,
) -> None:
    shown = ""
    async for chunk in chunks:
        reader.feed(chunk)
        if on_text and (text := visible(reader.answer.text, plan)) != shown:
            shown = text
            await on_text(text)
        if on_call and (writing := reader.writing):
            await on_call(writing.name, writing.arguments)
        elif on_call and (written := call_in_text(reader.answer.text, plan)):
            await on_call(*written)


def _hidden_failure(answer: Answer) -> RequestFailed | None:
    """Problems that come as if they were an answer."""
    if answer.error:
        return from_body(answer.error, started=True)
    if not answer.is_whole:
        how = f"with “{answer.finish}”" if answer.finish else "without saying that it was finished"
        return RequestFailed(f"The answer ended {how}.", started=True)
    return None


def _has_output(answer: Answer) -> bool:
    return bool(answer.text or answer.calls or answer.reasoning)


def _no_images(model: KnownModel) -> str:
    return f"{model.name} cannot see images. Choose a model that can, or describe what they show."
