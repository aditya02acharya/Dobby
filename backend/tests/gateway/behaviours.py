"""Ways for a gateway to be difficult that the mock gateway does not have by itself."""

from collections.abc import Callable

from mock_gateway.errors import GatewayError
from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest, ToolCall
from mock_gateway.scenarios.plain import plain


def _refuse(field: str, message: str, status: int = 400) -> Callable[[ModelRequest], Reply]:
    def respond(request: ModelRequest) -> Reply:
        if field in request.raw:
            raise GatewayError(status, message, param=field)
        return plain(request)

    return respond


def text_tools(request: ModelRequest) -> Reply:
    """An open model behind a server without tool calling, using the text form it was taught."""
    if request.tools:
        raise GatewayError(400, "text-tools does not support tools")
    if "<tool_result" in request.last_user:
        return Reply(text=f"Answered from: {request.last_user}")
    if "get_weather" not in request.system:
        return plain(request)
    call = '{"name": "get_weather", "arguments": {"city": "Lisbon"}}'
    broken = '{"name": "get_weather", "arguments": {"city": '
    block = broken if "broken" in request.last_user else call
    return Reply(text=f"I will look.\n<tool_call>\n{block}\n</tool_call>")


def ignores_schema(request: ModelRequest) -> Reply:
    """Accepts a response format and pays no attention to it, until it is told in words."""
    if request.tool_choice.name or "JSON schema is" in request.last_user:
        return plain_answer(request)
    return Reply(text="Moby-Dick is by Herman Melville.")


def plain_answer(request: ModelRequest) -> Reply:
    return Reply(text='Here you are:\n```json\n{"title": "Moby-Dick", "pages": 635}\n```')


def wrong_twice(request: ModelRequest) -> Reply:
    return Reply(text='{"title": "Moby-Dick", "pages": "many"}')


def cut_off(request: ModelRequest) -> Reply:
    if request.max_output and request.max_output > 2_000:
        return plain_answer(request)
    return Reply(text='{"title": "Moby', finish="length")


def cut_tool_call(request: ModelRequest) -> Reply:
    broken = ToolCall("get_weather", '{"city": "Lis')
    return Reply(calls=(broken,), finish="length")


def thinks_aloud(request: ModelRequest) -> Reply:
    return Reply(text="<think>\nThe user greets me.\n</think>\n\nHello to you.")


def no_responses_api(request: ModelRequest) -> Reply:
    if request.wire == "responses":
        raise GatewayError(404, "Not Found")
    if request.tools and request.effort != "none":
        raise GatewayError(400, "This model is only supported in v1/responses.")
    return plain(request)


def no_credit(request: ModelRequest) -> Reply:
    raise GatewayError(429, "You exceeded your current quota.", code="insufficient_quota")


def blocked(request: ModelRequest) -> Reply:
    raise GatewayError(403, "The input was flagged.", error_type="content_policy_violation")


def patience(request: ModelRequest) -> Reply:
    raise GatewayError(429, "Come back later.", headers={"Retry-After": "600"})


def extra_models() -> list[Model]:
    def model(name: str, respond: Callable[[ModelRequest], Reply], **changes: object) -> Model:
        return Model(f"odd/{name}", f"Odd: {name}", "", respond, **changes)  # ty: ignore[invalid-argument-type]

    completion_field = (
        "'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead."
    )
    too_many = "max_tokens is too large: this model supports at most 3000 completion tokens"

    def small_answers(request: ModelRequest) -> Reply:
        if (request.max_output or 0) > 3_000:
            raise GatewayError(400, too_many, param="max_tokens")
        return plain(request)

    return [
        model("text-tools", text_tools),
        model("ignores-schema", ignores_schema),
        model("wrong-twice", wrong_twice),
        model("cut-off", cut_off),
        model("cut-tool-call", cut_tool_call),
        model("thinks-aloud", thinks_aloud),
        model("no-responses-api", no_responses_api, reasoning=True),
        model("no-credit", no_credit),
        model("blocked", blocked),
        model("patience", patience),
        model("refusal", lambda _: Reply(text="", finish="content_filter")),
        model("completion-field", _refuse("max_tokens", completion_field)),
        model("own-temperature", _refuse("temperature", "Unsupported parameter: temperature")),
        model("no-effort", _refuse("reasoning", "Unrecognized request argument: reasoning")),
        model("small-answers", small_answers),
        model("claims-vision", plain),
        model("other-model", plain, answers_as="mock/plain"),
    ]
