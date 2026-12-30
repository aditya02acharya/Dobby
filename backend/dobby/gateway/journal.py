"""What a job's trace says about its model calls."""

from typing import Any

from dobby.store.events import EventLog
from dobby.store.session import Database

from .answer import Answer
from .errors import Feature
from .registry import KnownModel
from .served import is_same_model
from .types import ModelCall, ModelTurn

_CHANGES = {
    Feature.TOOLS: "Tools are described in the text, because this model has no tool calling here. "
    "That is less reliable.",
    Feature.TOOL_CHOICE: "The model could not be made to use a certain tool.",
    Feature.PARALLEL_TOOLS: "The model could not be told to use one tool at a time.",
    Feature.SCHEMA: "The form of the answer is checked here, because the model does not take a "
    "strict one.",
    Feature.JSON_MODE: "The form of the answer is only described in words.",
    Feature.CHAT: "Asked through the Responses API, which this model needs for this.",
    Feature.RESPONSES: "Asked through chat completions, because there is no Responses API here.",
    Feature.TEMPERATURE: "The model uses its own temperature.",
    Feature.REASONING: "The model decides itself how much it thinks.",
    Feature.THOUGHTS: "The model works without its earlier thinking, because the conversation "
    "around it was shortened or changed.",
    Feature.OUTPUT_SIZE: "The model gives shorter answers than were asked for.",
    Feature.CREDIT: "Asked for a shorter answer, because the credit at the gateway is running out.",
}


class Journal:
    def __init__(self, database: Database, events: EventLog) -> None:
        self._database = database
        self._events = events
        self._reported: set[tuple[str | None, str, str]] = set()

    async def called(
        self, call: ModelCall, turn: ModelTurn, wire: str, *, seconds: float, failures: int
    ) -> None:
        usage = turn.usage
        data = {
            "model": call.model_ref,
            "served_model": turn.model,
            "provider": turn.provider,
            "wire": wire,
            "purpose": call.purpose,
            "strand_id": call.strand_id,
            "finish": turn.finish,
            "input_tokens": usage.input_tokens,
            "cached_tokens": usage.cached_tokens,
            "output_tokens": usage.output_tokens,
            "seconds": round(seconds, 2),
            "failures": failures,
            "notes": list(turn.notes),
        }
        await self._write(call, "model.called", data)

    async def adapted(
        self, call: ModelCall, model: KnownModel, feature: Feature, reason: str
    ) -> list[str]:
        """Tell the job's readers what is done differently, if it makes a difference to them."""
        note = _CHANGES.get(feature)
        if note is None:
            return []
        data = {"model": call.model_ref, "name": model.name, "note": note, "reason": reason[:300]}
        await self._write(call, "model.degraded", data)
        return [note]

    async def note_served(self, call: ModelCall, model: KnownModel, answer: Answer) -> list[str]:
        """Say when another model answered than the one that was asked. Once for each job."""
        if is_same_model(model.model_id, answer.model):
            return []
        note = f"{answer.model} answered, although {model.model_id} was asked."
        key = (call.job_id, call.model_ref, answer.model)
        if key not in self._reported:
            self._reported.add(key)
            data = {"model": call.model_ref, "name": model.name, "note": note, "reason": ""}
            await self._write(call, "model.degraded", data)
        return [note]

    async def _write(self, call: ModelCall, kind: str, data: dict[str, Any]) -> None:
        if call.job_id is None:
            return
        async with self._database.session() as session:
            await self._events.append(session, call.job_id, kind, data)
