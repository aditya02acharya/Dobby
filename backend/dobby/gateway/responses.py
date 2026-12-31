"""The Responses API, always without storing anything at the provider."""

from typing import Any

from .answer import Answer, RawCall, as_object, as_text, objects, read_usage
from .chat import ANSWER_TOOL, described
from .conversation import Message, kept_items, text_of
from .json_schema import parameters_of
from .plan import Plan, Rung
from .types import ModelCall, ToolSpec

PATH = "/responses"
_SEALED = "reasoning.encrypted_content"


def write_request(
    call: ModelCall, plan: Plan, system: str, messages: list[Message]
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": call.model_ref.partition("/")[2],
        "input": [item for message in messages for item in _items(message, plan)],
        "max_output_tokens": plan.max_output,
        "store": False,
        "include": [_SEALED],  # the reasoning itself, because nothing is stored
    }
    if system:
        body["instructions"] = system
    body |= _tools(call, plan)
    if plan.shape and plan.rung in (Rung.STRICT, Rung.LOOSE):
        shape = {"type": "json_schema", **described(plan.shape, plan.rung)}
        body["text"] = {"format": shape}
    elif plan.rung == Rung.JSON:
        body["text"] = {"format": {"type": "json_object"}}
    if plan.temperature is not None:
        body["temperature"] = plan.temperature
    if plan.effort is not None:
        body["reasoning"] = {"effort": plan.effort}
    return body


def _tools(call: ModelCall, plan: Plan) -> dict[str, Any]:
    if plan.rung == Rung.TOOL and plan.shape:
        tool = ToolSpec(ANSWER_TOOL, "Give your answer.", plan.shape.loose)
        return {
            "tools": [_tool(tool)],
            "tool_choice": {"type": "function", "name": ANSWER_TOOL},
        }
    if not call.tools or not plan.native_tools or plan.shape:
        return {}
    body: dict[str, Any] = {"tools": [_tool(tool) for tool in call.tools]}
    choice = call.tool_choice
    if choice == "none" or (choice != "auto" and plan.force_tools):
        named = {"type": "function", "name": choice}
        body["tool_choice"] = choice if choice in ("none", "required") else named
    if not call.parallel_tools and plan.parallel_field:
        body["parallel_tool_calls"] = False
    return body


def _tool(tool: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description,
        "parameters": parameters_of(tool.parameters),
        "strict": False,  # it is on by default here, and would change the schema
    }


def _items(message: Message, plan: Plan) -> list[dict[str, Any]]:
    content = message.get("content")
    match message["role"]:
        case "tool":
            call_id = message["tool_call_id"]
            output = _parts(content) if isinstance(content, list) else content
            return [{"type": "function_call_output", "call_id": call_id, "output": output}]
        case "assistant":
            if kept := kept_items(message, "responses"):
                return [each for each in kept if plan.return_thoughts or not _is_thought(each)]
            said = [{"type": "output_text", "text": text_of(content)}]
            words = [{"type": "message", "role": "assistant", "content": said}] if content else []
            return words + [_written(call) for call in message.get("tool_calls") or []]
        case role:
            parts = _parts(content) if isinstance(content, list) else content
            return [{"type": "message", "role": role, "content": parts}]


def _is_thought(item: dict[str, Any]) -> bool:
    return item.get("type") == "reasoning"


def _written(call: dict[str, Any]) -> dict[str, Any]:
    return {"type": "function_call", "call_id": call["id"], **call["function"]}


def _parts(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for part in content:
        if part.get("type") == "image_url":
            result.append({"type": "input_image", "image_url": part["image_url"]["url"]})
        else:
            result.append({"type": "input_text", "text": part.get("text") or ""})
    return result


class ResponsesReader:
    """Follows the stream of events. The last one repeats the whole answer and is believed."""

    def __init__(self) -> None:
        self.answer = Answer()
        self._items: dict[int, dict[str, Any]] = {}
        self.writing: RawCall | None = None  # the call that arrived last, finished or not

    def feed(self, event: dict[str, Any]) -> None:
        item = as_object(event.get("item"))
        match event.get("type"):
            case "response.output_text.delta":
                self.answer.text += text_of(event.get("delta"))
            case "response.output_item.added" if item.get("type") == "function_call":
                self.writing = RawCall(name=str(item.get("name") or ""))
            case "response.function_call_arguments.delta" if self.writing:
                self.writing.arguments += text_of(event.get("delta"))
            case "response.output_item.done" if item:
                index = event.get("output_index")
                self._items[index if isinstance(index, int) else len(self._items)] = item
            case "error":
                self.answer.error = as_object(event.get("error")) or event
            case _:
                if isinstance(response := event.get("response"), dict):
                    self._read_response(response)
                elif event.get("object") == "response":  # a gateway may not stream at all
                    self._read_response(event)

    def close(self) -> Answer:
        items = [item for _, item in sorted(self._items.items())]
        answer = self.answer
        texts, thoughts = [], []
        for item in items:
            match item.get("type"):
                case "message":
                    parts = objects(item.get("content"))
                    texts.append(text_of(parts))
                    answer.refusal += "".join(text_of(part.get("refusal")) for part in parts)
                case "function_call":
                    arguments = as_text(item.get("arguments"))
                    call_id = str(item.get("call_id") or item.get("id") or "")
                    answer.calls.append(RawCall(call_id, str(item.get("name") or ""), arguments))
                case "reasoning":
                    thoughts.append(text_of(item.get("summary")) or text_of(item.get("content")))
        answer.text = "".join(texts) or answer.text
        answer.reasoning = "\n".join(filter(None, thoughts))
        if answer.finish is not None:
            answer.items = [_kept(item) for item in items if _can_return(item)]
        return answer

    def _read_response(self, response: dict[str, Any]) -> None:
        answer = self.answer
        answer.model = str(response.get("model") or "") or answer.model
        answer.provider = str(response.get("provider") or "") or answer.provider
        answer.generation_id = str(response.get("id") or "") or answer.generation_id
        answer.usage = read_usage(response.get("usage")) or answer.usage
        answer.error = response.get("error") or answer.error
        status = response.get("status")
        if status in ("in_progress", "queued", None):
            return
        if output := objects(response.get("output")):
            self._items = dict(enumerate(output))
        if status == "completed":
            answer.finish = "stop"
        elif status == "incomplete":
            reason = str(as_object(response.get("incomplete_details")).get("reason"))
            answer.finish = "content_filter" if reason == "content_filter" else "length"
        else:
            answer.finish = "failed"


def _can_return(item: dict[str, Any]) -> bool:
    """Reasoning can only come back sealed: the provider kept no copy to look up by its id."""
    return item.get("type") != "reasoning" or bool(item.get("encrypted_content"))


def _kept(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if key != "status"}
