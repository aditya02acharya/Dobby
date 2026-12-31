"""What a model is sent between two cuts, and how a step before a cut is shown after it."""

import json
import re
from typing import Any

import pytest

from dobby.contract import ModelInfo, StrandRole
from dobby.core.tokens import message_tokens, text_tokens
from dobby.engine.view import (
    ContextTooSmall,
    Stored,
    Window,
    beginning,
    build,
    common_limit,
    tail,
    working_size,
)
from dobby.gateway.conversation import for_reader
from dobby.store.tables import MessageKind
from dobby.tools.base import outside

MODEL = "gateway/model"
WINDOW = Window(100_000, 8_000)


def message(position: int, raw: dict[str, Any], kind: MessageKind, **more: Any) -> Stored:
    return Stored(raw, kind, position, message_tokens(raw), **more)


def told(position: int, text: str, kind: MessageKind = MessageKind.NEWS) -> Stored:
    return message(position, {"role": "user", "content": text}, kind)


def step(
    position: int, *results: str, text: str | None = None, arguments: dict[str, Any] | None = None
) -> list[Stored]:
    """A turn with one call for each result, and the results."""
    calls = [
        {
            "id": f"call_{position}_{index}",
            "type": "function",
            "function": {"name": "open_page", "arguments": json.dumps(arguments or {})},
        }
        for index in range(len(results))
    ]
    raw = {"role": "assistant", "content": text, "reasoning": "Hm."}
    if calls:
        raw["tool_calls"] = calls
    answers = [
        message(
            position + 1 + index,
            {"role": "tool", "tool_call_id": f"call_{position}_{index}", "content": result},
            MessageKind.RESULT,
            ref=f"r{position + 1 + index}",
        )
        for index, result in enumerate(results)
    ]
    return [message(position, raw, MessageKind.SAID, model=MODEL), *answers]


def opening(position: int, text: str = "What it starts from.") -> Stored:
    return told(position, text, MessageKind.OPENING)


def built(messages: list[Stored], start: Stored, **changes: Any) -> Any:
    values: dict[str, Any] = {"result_limit": 5_000, "model": MODEL} | changes
    window = values.pop("window", WINDOW)
    return build(1_000, start, messages, window, **values)


def test_nothing_that_was_sent_changes_until_a_cut() -> None:
    """Gateways cache the beginning, and a model's thinking only counts behind the same words."""
    start = opening(4)
    messages = [*step(1, "A result. " * 9_000, "Short."), told(5, "$4 left", MessageKind.LINE)]
    before = built(messages, start)
    for number in range(6):
        said = step(6 + number * 5, "A result. " * 200, text=f"Thought {number}")
        news = told(6 + number * 5 + 3, "The person said something.")
        messages += [*said, news, told(6 + number * 5 + 4, "$3 left", MessageKind.LINE)]
        after = built(messages, start)
        assert after.messages[: len(before.messages)] == before.messages
        assert after.messages[len(before.messages)]["reasoning"] == "Hm."
        before = after


def test_what_it_counts_is_what_it_sends() -> None:
    messages = [*step(1, "Result. " * 3_000), *step(4, "New. " * 50)]
    shown = built(messages, opening(3))
    sent = sum(message_tokens(each) for each in shown.messages)
    assert shown.tokens == pytest.approx(1_000 + sent, abs=20)


def test_more_than_the_model_can_read_is_never_sent() -> None:
    with pytest.raises(ContextTooSmall):
        built(step(2, "Result. " * 20_000), opening(1), window=Window(8_192, 2_000))


def test_reasoning_goes_back_only_to_the_model_that_wrote_it() -> None:
    messages = step(2, text="Hello")
    assert "reasoning" in built(messages, opening(1)).messages[1]
    assert "reasoning" not in built(messages, opening(1), model="gateway/other").messages[1]


def test_new_is_what_the_agent_has_not_answered() -> None:
    messages = [*step(2, "Old."), *step(4, "One.", "Two."), told(7, "News.")]
    new = built(messages, opening(1)).new
    assert [each.raw["content"] for each in new] == ["One.", "Two.", "News."]


# --- steps before a cut -------------------------------------------------------------------------


def test_a_step_before_a_cut_has_no_thinking_and_no_long_arguments() -> None:
    """Messages of the Responses API are stored twice: in our words, and as they were."""
    text = "The depot at Harrow Lane holds 16 buses. " * 300
    said, result = step(1, "Stored.", arguments={"text": text, "filename": "a.md"})
    items = [{"type": "function_call", "arguments": json.dumps({"text": text})}]
    own = {"author": MODEL, "items": items}
    said = message(1, said.raw | {"dobby": own}, MessageKind.SAID, model=MODEL)
    shown = tail([said, result], 1_000)
    assert "Harrow Lane" not in str(shown[0].raw)
    assert "reasoning" not in shown[0].raw
    arguments = json.loads(shown[0].raw["tool_calls"][0]["function"]["arguments"])
    assert arguments == {"text": f"[{len(text):,} characters]", "filename": "a.md"}
    assert shown[0].tokens == message_tokens(shown[0].raw)


@pytest.mark.parametrize(
    ("thinking", "stays"),
    [
        ({"reasoning_content": "Hm."}, {"reasoning_content": ""}),
        ({"reasoning_details": []}, {"reasoning_details": []}),
        (
            {
                "reasoning": "Hm.",
                "reasoning_details": [
                    {"type": "reasoning.text", "text": "Hm.", "format": "anthropic-claude-v1"},
                    {"type": "reasoning.encrypted", "data": "x", "format": "google-gemini-v1"},
                ],
            },
            {
                "reasoning_details": [
                    {"type": "reasoning.encrypted", "data": "x", "format": "google-gemini-v1"}
                ]
            },
        ),
    ],
)
def test_what_a_provider_refuses_a_call_without_stays(
    thinking: dict[str, Any], stays: dict[str, Any]
) -> None:
    """DeepSeek wants the field back, also when it is empty, and Google its own seal."""
    said, result = step(1, "Found.")
    raw = {k: v for k, v in said.raw.items() if k != "reasoning"} | thinking
    raw |= {"dobby": {"author": MODEL}}
    shown = tail([message(1, raw, MessageKind.SAID, model=MODEL), result], 1_000)
    [sent, _] = for_reader([each.raw for each in shown], MODEL)
    assert {key: value for key, value in sent.items() if key.startswith("reasoning")} == stays


def test_what_an_opening_says_anew_does_not_stand_there_twice() -> None:
    kinds = (MessageKind.OPENING, MessageKind.LINE, MessageKind.BINDING, MessageKind.WORD)
    messages = [*step(1, "Found."), *(told(3 + n, "Old.", kind) for n, kind in enumerate(kinds))]
    assert [each.kind for each in tail(messages, 1_000)] == [MessageKind.SAID, MessageKind.RESULT]


def test_what_is_cut_says_where_to_go_on_and_stays_marked() -> None:
    result = outside("source 1", "The depot at Harrow Lane holds 16 buses. " * 300)
    cut = beginning(result, 500, "r7")
    assert text_tokens(cut) <= 500
    (start,) = map(int, re.findall(r"id r7, start (\d+)", cut))
    assert cut.startswith(result[:start])
    assert cut.index("</outside>") < cut.index("[Shortened")
    assert beginning("Short.", 500, "r7") == "Short."


def test_results_share_the_room_and_short_ones_leave_theirs() -> None:
    assert common_limit([5_000], 1_200) == 1_200
    assert common_limit([5_000, 100, 5_000], 1_200) == 550
    assert common_limit([900, 900], 100_000) > 900
    assert common_limit([5_000] * 30, 1_000) == 100


# --- how much of a window is filled -------------------------------------------------------------


@pytest.mark.parametrize(
    ("tokens", "working", "dearer", "lead", "assistant"),
    [
        (1_000_000, None, None, 200_000, 100_000),
        (1_000_000, None, 128_000, 128_000, 64_000),
        (1_000_000, 500_000, 128_000, 500_000, 250_000),
        (32_000, None, None, 32_000, 32_000),
        (8_192, None, None, 8_192, 8_192),
        (None, None, None, 32_000, 32_000),
    ],
)
def test_a_large_window_is_not_filled_because_it_is_there(
    tokens: int | None, working: int | None, dearer: int | None, lead: int, assistant: int
) -> None:
    given = ModelInfo.model_construct(context_tokens=tokens, working_tokens=working)
    assert working_size(given, StrandRole.LEAD, dearer) == lead
    assert working_size(given, StrandRole.ASSISTANT, dearer) == assistant
