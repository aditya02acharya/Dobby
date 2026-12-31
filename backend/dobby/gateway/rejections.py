"""Finding out which part of a request a model or gateway cannot handle."""

import re
from typing import Any

from .errors import Feature
from .failures import RequestFailed
from .tokens import request_tokens

_NOT_SUPPORTED = re.compile(
    r"not.support|n[o']t support|unsupported|unrecogni[sz]ed|unknown (parameter|field|argument)"
    r"|extra (inputs|fields)|not permitted|not allowed|no endpoints found|cannot be used"
    r"|only the default|not available|not enabled|--enable|invalid (parameter|value|type|schema)"
    r"|instead|only supported"
)
_THIS_SCHEMA = re.compile(
    r"invalid schema for (response_format|text\.format)|output_config\.format"
)
_THIS_TOOL = re.compile(r"invalid schema for function|invalid tool name")
_NUMBER = r"(\d{1,3}(?:,\d{3})+|\d+)"
_OUTPUT_LIMIT = re.compile(
    r"(?:max_tokens|max_completion_tokens|max_output_tokens|completion tokens).*?(?:"
    r"(?:at most|less than or equal to|up to|maximum(?: value)? (?:is|of)|<=)\D{0,20}" + _NUMBER
    + r"|\[\s*\d+\s*,\s*" + _NUMBER + r"\s*\]"  # a range
    + r"|> " + _NUMBER + r",? which is the maximum)"
)  # fmt: skip
# The credit that is left suffices for a shorter answer.
_AFFORDABLE = re.compile(r"can only afford " + _NUMBER)
_WINDOW = re.compile(
    r"(?:context|sequence) (?:length|window|size)(?: is| of| \()? ?" + _NUMBER
    + r"|context limit: \d+ \+ \d+ > " + _NUMBER
)  # fmt: skip
_THOUGHTS = re.compile(
    r"block_binding|thinking-binding|invalid .?signature.? in .?thinking"
    r"|expected .?thinking.? or .?redacted_thinking|thinking.? blocks? .{0,60}cannot be modified"
)
_CHANGED_BEFORE = "bound to a different"  # thinking that came back behind other words
_LEAST_LIMIT = 100  # tokens; a smaller number was not meant as a limit
_ANY_PARAMETER = re.compile(r"handle the requested parameters")

# Each feature with the words that name it, most specific first: messages about one feature often
# mention another.
_WORDS: tuple[tuple[Feature, re.Pattern[str]], ...] = (
    (Feature.CHAT, re.compile(r"v1/responses|responses api|responses endpoint")),
    (Feature.STREAM_USAGE, re.compile(r"stream_options|include_usage")),
    (Feature.PARALLEL_TOOLS, re.compile(r"parallel_tool_calls|parallel tool")),
    (Feature.MAX_TOKENS, re.compile(r"\bmax_tokens\b")),
    (Feature.MAX_COMPLETION_TOKENS, re.compile(r"max_completion_tokens")),
    (Feature.TEMPERATURE, re.compile(r"temperature")),
    (Feature.TOOLS, re.compile(r"enable-auto-tool-choice")),  # vLLM without a tool parser
    (Feature.TOOL_CHOICE, re.compile(r"tool_choice|tool choice")),
    (Feature.REASONING, re.compile(r"reasoning|effort|thinking")),
    (Feature.JSON_MODE, re.compile(r"json_object|response_format|text\.format|json mode")),
    (
        Feature.SCHEMA,
        re.compile(r"response_format|json_schema|text\.format|structured|output schema"),
    ),
    (Feature.VISION, re.compile(r"image|vision|multimodal")),
    (Feature.TOOLS, re.compile(r"\btools?\b|tool use|tool calling|function")),
)
# What to give up first when the gateway does not say which parameter is the problem.
_LEAST_MISSED = (
    Feature.TEMPERATURE,
    Feature.PARALLEL_TOOLS,
    Feature.REASONING,
    Feature.JSON_MODE,
    Feature.SCHEMA,
    Feature.TOOL_CHOICE,
    Feature.TOOLS,
)


class FeatureRejected(Exception):
    """The same request without this feature may work."""

    def __init__(
        self,
        feature: Feature,
        failure: RequestFailed,
        *,
        lasting: bool = True,
        guessed: bool = False,
        limit: int | None = None,
        window: int | None = None,
    ) -> None:
        super().__init__(failure.message)
        self.feature = feature
        self.failure = failure
        self.lasting = lasting  # False when only this request is at fault, not the model
        self.guessed = guessed  # the gateway did not say which part it was
        self.limit = limit  # tokens an answer may have, where size is the problem
        self.window = window  # tokens of question and answer together, for CONTEXT


def find_rejection(
    failure: RequestFailed, wire: str, body: dict[str, Any]
) -> FeatureRejected | None:
    text = failure.text
    if failure.status == 402 and (affordable := _AFFORDABLE.search(text)):
        limit = _read_number(affordable)
        return FeatureRejected(Feature.CREDIT, failure, lasting=False, limit=limit)
    if failure.started or failure.status not in (400, 404, 405, 422, 500, 501):
        return None
    used = _features_in(wire, body)
    if _CHANGED_BEFORE in text or (wire == "messages" and _THOUGHTS.search(text)):
        # The setting that lets the provider drop such thoughts itself may be what is not known.
        return FeatureRejected(Feature.THOUGHTS, failure, lasting="signature" not in text)
    if _THIS_TOOL.search(text):
        return None
    if _THIS_SCHEMA.search(text) and Feature.SCHEMA in used:
        return FeatureRejected(Feature.SCHEMA, failure, lasting=False)
    if (match := _WINDOW.search(text)) and (window := _read_number(match)) >= _LEAST_LIMIT:
        room = window - request_tokens(body)
        return FeatureRejected(Feature.CONTEXT, failure, limit=room, window=window)
    if (match := _OUTPUT_LIMIT.search(text)) and (limit := _read_number(match)) >= _LEAST_LIMIT:
        return FeatureRejected(Feature.OUTPUT_SIZE, failure, limit=limit)
    if _ANY_PARAMETER.search(text):
        chosen = next((feature for feature in _LEAST_MISSED if feature in used), None)
        return FeatureRejected(chosen, failure, guessed=True) if chosen else None
    if named := _named_in(failure, used):
        return FeatureRejected(named, failure)
    if Feature.RESPONSES in used and failure.status in (404, 405, 501) and "model" not in text:
        return FeatureRejected(Feature.RESPONSES, failure)
    return None


def _named_in(failure: RequestFailed, used: set[Feature]) -> Feature | None:
    if not _NOT_SUPPORTED.search(failure.text):
        return None
    if failure.param.startswith("messages") and Feature.VISION not in used:
        return None
    named = f"{failure.param.lower()} {failure.text}"
    return next((each for each, words in _WORDS if each in used and words.search(named)), None)


def _read_number(match: re.Match[str]) -> int:
    return int(next(filter(None, match.groups())).replace(",", ""))


def _features_in(wire: str, body: dict[str, Any]) -> set[Feature]:
    """Only what was sent can have been rejected."""
    if wire == "messages":
        return _features_in_messages(body)
    used = {Feature.RESPONSES if wire == "responses" else Feature.CHAT}
    simple = {
        "stream_options": Feature.STREAM_USAGE,
        "parallel_tool_calls": Feature.PARALLEL_TOOLS,
        "max_tokens": Feature.MAX_TOKENS,
        "max_completion_tokens": Feature.MAX_COMPLETION_TOKENS,
        "temperature": Feature.TEMPERATURE,
        "tools": Feature.TOOLS,
        "reasoning": Feature.REASONING,
        "reasoning_effort": Feature.REASONING,
    }
    used |= {feature for name, feature in simple.items() if name in body}
    if body.get("tool_choice") not in (None, "auto"):
        used.add(Feature.TOOL_CHOICE)
    output = body.get("response_format") or body.get("text", {}).get("format")
    if output:
        used.add(Feature.JSON_MODE if output["type"] == "json_object" else Feature.SCHEMA)
    if has_images(body.get("messages") or body.get("input") or []):
        used.add(Feature.VISION)
    return used


def _features_in_messages(body: dict[str, Any]) -> set[Feature]:
    choice, settings = body.get("tool_choice") or {}, body.get("output_config") or {}
    used = {
        Feature.TOOLS: "tools" in body,
        Feature.TOOL_CHOICE: choice.get("type") in ("any", "tool"),
        Feature.PARALLEL_TOOLS: "disable_parallel_tool_use" in choice,
        Feature.SCHEMA: "format" in settings,
        Feature.REASONING: "effort" in settings or "thinking" in body,
        Feature.VISION: has_images(body["messages"]),
    }
    return {feature for feature, is_used in used.items() if is_used}


def has_images(messages: list[dict[str, Any]]) -> bool:
    parts = [part for m in messages if isinstance(m.get("content"), list) for part in m["content"]]
    kinds = ("image_url", "input_image", "image")
    return any(part.get("type") in kinds for part in parts) or (
        any("tool_use_id" in part for part in parts) and has_images(parts)
    )
