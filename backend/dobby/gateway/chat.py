"""The chat completions API: writing requests and putting streamed answers together."""

from typing import Any

from .answer import Answer, RawCall, as_object, as_text, objects, read_usage
from .conversation import OWN_KEY, PRIVATE, Message, text_of
from .json_schema import is_json_object, parameters_of
from .plan import Plan, Rung, Shape
from .preset import Preset
from .types import ModelCall, ToolSpec

PATH = "/chat/completions"
ANSWER_TOOL = "answer"  # the tool a model is made to call when that is how it gives a shape


def write_request(
    call: ModelCall, plan: Plan, preset: Preset, system: str, messages: list[Message]
) -> dict[str, Any]:
    opening = [{"role": "system", "content": system}] if system else []
    left_out = (OWN_KEY,) if plan.return_thoughts else (OWN_KEY, *PRIVATE)
    rest = [{key: v for key, v in m.items() if key not in left_out} for m in messages]
    body: dict[str, Any] = {
        "model": call.model_ref.partition("/")[2],
        "messages": opening + rest,
        plan.output_field: plan.max_output,
    }
    body |= _tools(call, plan) | _shape(plan)
    if plan.temperature is not None:
        body["temperature"] = plan.temperature
    if plan.effort is not None:
        if preset.routes_providers:
            body["reasoning"] = {"effort": plan.effort}
        else:
            body["reasoning_effort"] = plan.effort
    if plan.stream_usage:
        body["stream_options"] = {"include_usage": True}
    return body


def _tools(call: ModelCall, plan: Plan) -> dict[str, Any]:
    if plan.rung == Rung.TOOL and plan.shape:
        tool = ToolSpec(ANSWER_TOOL, "Give your answer.", plan.shape.loose)
        return {"tools": [_tool(tool)], "tool_choice": _choice(ANSWER_TOOL)}
    if not call.tools or not plan.native_tools or plan.shape:
        return {}
    body: dict[str, Any] = {"tools": [_tool(tool) for tool in call.tools]}
    if call.tool_choice == "none" or (call.tool_choice != "auto" and plan.force_tools):
        body["tool_choice"] = _choice(call.tool_choice)
    if not call.parallel_tools and plan.parallel_field:
        body["parallel_tool_calls"] = False
    return body


def _tool(tool: ToolSpec) -> dict[str, Any]:
    function = {
        "name": tool.name,
        "description": tool.description,
        "parameters": parameters_of(tool.parameters),
    }
    return {"type": "function", "function": function}


def _choice(choice: str) -> Any:
    if choice in ("auto", "none", "required"):
        return choice
    return {"type": "function", "function": {"name": choice}}


def _shape(plan: Plan) -> dict[str, Any]:
    if plan.shape is None or plan.rung not in (Rung.STRICT, Rung.LOOSE, Rung.JSON):
        return {}
    if plan.rung == Rung.JSON:
        return {"response_format": {"type": "json_object"}}
    return {
        "response_format": {"type": "json_schema", "json_schema": described(plan.shape, plan.rung)}
    }


def described(shape: Shape, rung: Rung) -> dict[str, Any]:
    strict = rung == Rung.STRICT and shape.strict is not None
    return {"name": shape.name, "schema": shape.strict if strict else shape.loose, "strict": strict}


class ChatReader:
    """Puts an answer together from its pieces, whichever way a gateway numbers them."""

    def __init__(self) -> None:
        self.answer = Answer()
        self._calls: list[tuple[object, RawCall]] = []  # with the index each was announced under
        self._details: list[dict[str, Any]] | None = None

    def feed(self, chunk: dict[str, Any]) -> None:
        answer = self.answer
        answer.model = answer.model or str(chunk.get("model") or "")
        answer.provider = answer.provider or str(chunk.get("provider") or "")
        answer.generation_id = answer.generation_id or str(chunk.get("id") or "")
        answer.usage = read_usage(chunk.get("usage")) or answer.usage
        choices = objects(chunk.get("choices"))
        if not choices:
            # Usage alone comes last. Some gateways also add it to every piece of the answer.
            answer.reached_end |= answer.usage.reported
            return
        choice = choices[0]
        whole = as_object(choice.get("message"))
        said = whole or as_object(choice.get("delta"))
        answer.reached_end |= bool(whole)
        answer.text += text_of(said.get("content"))
        answer.refusal += text_of(said.get("refusal"))
        self._think(said)
        for piece in objects(said.get("tool_calls")):
            self._add_call_piece(piece, is_whole=bool(whole))
        if finish := choice.get("finish_reason"):
            answer.finish = str(finish).lower()
        answer.error = choice.get("error") or answer.error

    @property
    def writing(self) -> RawCall | None:
        """The call that arrived last, finished or not."""
        return self._calls[-1][1] if self._calls else None

    def close(self) -> Answer:
        self.answer.calls = [call for _, call in self._calls]
        if self._details is not None:
            self.answer.message["reasoning_details"] = self._details
            if self.answer.reasoning:
                self.answer.message["reasoning"] = self.answer.reasoning
        return self.answer

    def _think(self, said: dict[str, Any]) -> None:
        if isinstance(content := said.get("reasoning_content"), str):
            kept = self.answer.message.get("reasoning_content", "")
            self.answer.message["reasoning_content"] = kept + content
        self.answer.reasoning += text_of(said.get("reasoning") or said.get("reasoning_content"))
        if isinstance(details := said.get("reasoning_details"), list):
            self._details = self._details or []
            for detail in objects(details):
                _add_detail(self._details, detail)

    def _add_call_piece(self, piece: dict[str, Any], *, is_whole: bool) -> None:
        function = as_object(piece.get("function"))
        call_id, name = str(piece.get("id") or ""), str(function.get("name") or "")
        call = None if is_whole else self._call_for(piece.get("index"), call_id, name)
        if call is None:
            call = RawCall()
            self._calls.append((piece.get("index"), call))
        call.id = call.id or call_id
        call.name = call.name or name
        call.arguments += as_text(function.get("arguments"))
        call.extra = call.extra or as_object(piece.get("extra_content"))

    def _call_for(self, index: object, call_id: str, name: str) -> RawCall | None:
        """The call this piece continues, or None when it starts a new one.

        The id decides, because some gateways number every call 0 and some give no number. Only
        pieces without an id go by their number, and without that they continue the last call.
        """
        if call_id:
            known = next((call for _, call in self._calls if call.id == call_id), None)
            if known:
                return known
        same = [call for at, call in self._calls if index is None or at == index]
        if not same:
            return None
        last = same[-1]
        if call_id:
            return last if not last.id and not last.arguments else None
        # Some repeat the name in every piece, and some send several whole calls without any id.
        starts_again = (
            name and last.arguments and (name != last.name or is_json_object(last.arguments))
        )
        return None if starts_again else last


def _add_detail(details: list[dict[str, Any]], piece: dict[str, Any]) -> None:
    """Text grows. Everything else is stated once, though it may be repeated."""
    index, kind = piece.get("index"), piece.get("type")
    same = (d for d in reversed(details) if d.get("index") == index and d.get("type") == kind)
    known = next(same, None)
    if known is None:
        details.append(dict(piece))
        return
    for key, value in piece.items():
        if key in ("text", "summary", "data") and isinstance(value, str):
            known[key] = (known.get(key) or "") + value
        elif value is not None:
            known[key] = value
