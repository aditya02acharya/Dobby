"""What the model is shown, for thousands of random jobs and for the cases that matter most."""

import json
import random
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from dobby.contract import ActionStatus, Verb
from dobby.core.tokens import message_tokens, text_tokens
from dobby.engine import wording
from dobby.engine.calls import limits_of
from dobby.engine.context import (
    CLEAR_AT,
    Context,
    ContextTooSmall,
    Records,
    Section,
    StoredMessage,
    Window,
    beginning,
    build_context,
)
from dobby.store.tables import ActionRow, DecisionRow
from dobby.tools.base import outside

WORDS = [
    "bus",
    "depot",
    "electric",
    "Straße",
    "電気",
    "budget",
    "104",
    "£3.2m",
    "the",
    "of",
    "“quoted”",
    "passenger",
    "{json}",
    "\n",
]
BRIEF = "1. State how many buses are electric. (required)"


def render(values: Mapping[str, str]) -> str:
    return "\n\n".join(f"{name}:\n{text}" for name, text in values.items() if text)


def words(chance: random.Random, most: int) -> str:
    return " ".join(chance.choices(WORDS, k=chance.randint(0, most)))


def tool_turn(number: int, *results: str, arguments: dict[str, Any] | None = None) -> list:
    calls = [
        {
            "id": f"call_{number}_{index}",
            "type": "function",
            "function": {"name": "open_page", "arguments": json.dumps(arguments or {})},
        }
        for index in range(len(results))
    ]
    turn = {"role": "assistant", "content": None, "tool_calls": calls}
    return [
        StoredMessage(turn, "gateway/model"),
        *(
            StoredMessage(
                {"role": "tool", "tool_call_id": call["id"], "content": result},
                recall_id=f"tcl_{number}_{index}",
                label="open_page",
            )
            for index, (call, result) in enumerate(zip(calls, results, strict=True))
        ),
    ]


def records(messages: list[StoredMessage], **changes: Any) -> Records:
    values: dict[str, Any] = {
        "system": "You lead this job.",
        "tool_tokens": 400,
        "request": "<request>\nWrite about buses\n</request>",
        "state": {
            "brief": Section(BRIEF),
            "sources": Section("[source 1] Audit", reopen="sources"),
            "notes": Section("- Look at depots", reopen="notes"),
        },
        "render_state": render,
        "messages": messages,
        "left": "$4.00 of $5.00",
        "model": "gateway/model",
    }
    return Records(**values | changes)


def tokens_of(shown: Context, given: Records) -> int:
    return (
        text_tokens(given.system)
        + given.tool_tokens
        + sum(message_tokens(message) for message in shown.messages)
    )


def random_job(chance: random.Random) -> list[StoredMessage]:
    messages: list[StoredMessage] = []
    for number in range(chance.randint(0, 40)):
        if chance.random() < 0.2:
            role = chance.choice(["user", "assistant"])
            text = words(chance, chance.choice([20, 3_000]))
            messages.append(StoredMessage({"role": role, "content": text}, "gateway/model"))
        else:
            results = [
                words(chance, chance.choice([10, 200, 9_000])) for _ in range(chance.randint(1, 5))
            ]
            messages += tool_turn(
                number, *results, arguments={"text": words(chance, chance.choice([5, 2_000]))}
            )
    return messages


@pytest.mark.parametrize("seed", range(150))
def test_it_always_fits_and_never_breaks_the_conversation(seed: int) -> None:
    chance = random.Random(seed)
    size = chance.choice([8_192, 16_000, 32_000, 128_000])
    window = Window(size, chance.choice([1_000, size // 4]))
    given = records(
        random_job(chance),
        request=words(chance, chance.choice([30, 20_000])),
        tool_tokens=chance.randint(0, 2_000),
        state={
            "brief": Section(f"{BRIEF} {words(chance, 200)}"),
            "corrections": Section(words(chance, 60)),
            "sources": Section(words(chance, 5_000), reopen="sources"),
            "notes": Section(words(chance, 5_000), reopen="notes"),
        },
    )
    shown = build_context(given, window)
    assert shown == build_context(given, window), "it depends on nothing but its input"
    assert tokens_of(shown, given) + window.output <= size
    assert given.state["brief"].text.strip() in shown.messages[-1]["content"]
    assert given.state["corrections"].text.strip() in shown.messages[-1]["content"]
    _is_acceptable(shown.messages)


def _is_acceptable(messages: list[dict[str, Any]]) -> None:
    """What gateways insist on: every call is answered, and no answer comes without its call."""
    open_calls: list[str] = []
    before = ""
    for message in messages:
        if message["role"] == "tool":
            open_calls.remove(message["tool_call_id"])
        else:
            assert not open_calls
            assert not before == message["role"] == "user"
            for call in message.get("tool_calls") or []:
                open_calls.append(call["id"])
                json.loads(call["function"]["arguments"])
        before = message["role"]
    assert not open_calls
    assert messages[0]["role"] == messages[-1]["role"] == "user"


def test_the_beginning_stays_the_same_so_that_it_can_be_cached() -> None:
    window = Window(100_000, 8_000)
    history = [m for number in range(6) for m in tool_turn(number, "A result. " * 50)]
    before = build_context(records(history), window)
    after = build_context(records(history + tool_turn(7, "One more")), window)
    assert after.messages[: len(before.messages) - 1] == before.messages[:-1]


def test_old_results_become_pointers_and_recent_ones_stay() -> None:
    history = [m for number in range(12) for m in tool_turn(number, f"Result {number}. " * 1_500)]
    shown = build_context(records(history), Window(64_000, 4_000))
    results = [m["content"] for m in shown.messages if m["role"] == "tool"]
    assert "recall with id tcl_0_0" in results[0]
    assert all(text.startswith("Result") for text in results[-4:])
    assert shown.used <= CLEAR_AT + 0.05
    assert not shown.summarise


def test_it_asks_for_a_summary_when_clearing_is_not_enough() -> None:
    said = [
        StoredMessage({"role": "assistant", "content": f"Thought {n}. " * 700}) for n in range(20)
    ]
    assert build_context(records(said), Window(32_000, 4_000)).summarise


def test_an_agreement_that_does_not_fit_is_an_error_and_not_shortened() -> None:
    given = records([], state={"brief": Section("Every word counts. " * 4_000)})
    with pytest.raises(ContextTooSmall):
        build_context(given, Window(8_192, 2_000))


def test_reasoning_goes_back_only_to_the_model_that_wrote_it() -> None:
    raw = {"role": "assistant", "content": "Hello", "reasoning_details": [{"data": "sealed"}]}
    window = Window(32_000, 4_000)
    same = build_context(records([StoredMessage(raw, "gateway/model")]), window)
    other = build_context(records([StoredMessage(raw, "gateway/other")]), window)
    assert "reasoning_details" in same.messages[1]
    assert "reasoning_details" not in other.messages[1]


def test_a_cleared_call_is_gone_from_every_copy_of_it() -> None:
    """Messages of the Responses API are stored twice: in our words, and as they were."""
    text = "The depot at Harrow Lane holds 16 buses. " * 300
    history = []
    for number in range(12):
        turn, *results = tool_turn(number, "Stored.", arguments={"text": text})
        items = [{"type": "function_call", "arguments": json.dumps({"text": text})}]
        own = {"author": "gateway/model", "items": items}
        history += [replace(turn, raw=turn.raw | {"dobby": own}), *results]
    shown = build_context(records(history), Window(64_000, 4_000))
    assert "cleared to save room" in str(shown.messages[1])
    assert "Harrow Lane" not in str(shown.messages[1])
    assert shown.used < CLEAR_AT + 0.05


def test_what_is_cut_says_where_to_go_on_and_stays_marked() -> None:
    result = outside("source 1", "The depot at Harrow Lane holds 16 buses. " * 300)
    cut = beginning(result, 500, "tcl_1")
    assert text_tokens(cut) <= 500
    (start,) = map(int, re.findall(r"id tcl_1, start (\d+)", cut))
    assert cut.startswith(result[:start])
    assert cut.index("</outside>") < cut.index("[Shortened")
    assert beginning("Short.", 500, "tcl_1") == "Short."


def test_a_summary_is_only_asked_for_when_it_saves_something() -> None:
    """In a small window the last few steps alone can fill it, and a summary leaves those alone."""
    recent = [each for number in range(4) for each in tool_turn(number, "Harrow Lane. " * 1_500)]
    earlier = StoredMessage({"role": "user", "content": "Depots. " * 900}, is_summary=True)
    one_step = tool_turn(9, "Stored.")
    window = Window(8_192, 1_000)
    assert not build_context(records([earlier, *one_step, *recent]), window).summarise
    many = [each for number in range(10, 40) for each in tool_turn(number, "Harrow Lane. " * 40)]
    assert build_context(records([earlier, *many, *recent]), window).summarise


def test_when_room_is_short_the_summary_keeps_more_than_a_single_step() -> None:
    recent = [each for number in range(4) for each in tool_turn(number, "Harrow Lane. " * 1_500)]
    summary = StoredMessage({"role": "user", "content": "Depots. " * 900}, is_summary=True)
    shown = build_context(records([summary, *recent]), Window(8_192, 6_000))
    first, *_, last = [each["content"] for each in shown.messages if each["content"]][:-1]
    assert text_tokens(first) > 2 * text_tokens(last)


def test_what_nobody_has_read_yet_is_shortened_last() -> None:
    """Otherwise a small window cuts off each file as it is opened, and the state calls it read."""
    old = [each for number in range(3) for each in tool_turn(number, "Harrow Lane. " * 300)]
    new = "The depot in Mill Road opens in May. " * 100
    news = StoredMessage({"role": "user", "content": "News: the budget has changed."})
    shown = build_context(records([*old, *tool_turn(3, new), news]), Window(8_192, 5_000))
    results = [each["content"] for each in shown.messages if each["role"] == "tool"]
    assert results[-1] == new
    assert all(len(each) < 2_000 for each in results[:-1])


def test_what_the_checks_found_is_shown_whole_after_a_long_way() -> None:
    """Whoever reads "Checks found problems" and not which hands the same work in again."""
    old = [each for number in range(12) for each in tool_turn(number, "Harrow Lane. " * 300)]
    found = "Checks found problems. " + "Line 3 has no source. " * 60
    repair = StoredMessage({"role": "user", "content": found})
    given = records([*old, *tool_turn(12, "Handed in."), repair])
    shown = build_context(given, Window(8_192, 6_300))
    assert found in shown.messages[-1]["content"]
    assert shown.left_out, "older steps made room for it"
    assert f"{shown.left_out} earlier messages did not fit" in shown.messages[-1]["content"]


def test_what_a_model_said_makes_room_for_what_it_opened_with_it() -> None:
    text = "The depot in Mill Road opens in May. " * 100
    said, result = tool_turn(1, text)
    said = replace(said, raw=said.raw | {"content": "I am thinking about depots. " * 200})
    shown = build_context(records([said, result]), Window(8_192, 6_100))
    assert [each["content"] for each in shown.messages if each["role"] == "tool"] == [text]


def test_a_result_of_which_nothing_is_left_says_what_it_was() -> None:
    old = [each for number in range(6) for each in tool_turn(number, "Harrow Lane. " * 300)]
    shown = build_context(records([*old, *tool_turn(6, "May. " * 700)]), Window(8_192, 5_700))
    results = [each["content"] for each in shown.messages if each["role"] == "tool"]
    assert results[:-1]
    assert all("open_page" in each and "recall with id" in each for each in results[:-1])


def test_results_are_cut_to_what_will_be_shown_and_short_ones_leave_their_share() -> None:
    assert limits_of([5_000], 2_048, 1_600) == [1_200]
    assert limits_of([5_000, 100, 5_000], 2_048, 1_600)[0] == 550
    assert limits_of([900, 900], 32_000, 100_000) == [32_000, 32_000]
    assert min(limits_of([5_000] * 30, 2_048, 1_000)) == 100


def test_the_window_is_not_shown_as_something_that_runs_out() -> None:
    """It is emptied as it fills. A model that reads of 1 per cent hands in what it has."""
    results = [each for number in range(4) for each in tool_turn(number, "Harrow Lane. " * 900)]
    shown = build_context(records(results), Window(8_192, 4_000))
    assert "window" not in shown.messages[-1]["content"]


def test_what_only_a_person_can_change_is_no_decision_for_the_agent() -> None:
    fewer = decision(1)
    fewer.text = f"Small model {wording.FEWER_TOOLS}"
    assert wording.decisions([fewer, decision(2)]) == "- Decision 2 (agent)"


def test_what_does_not_fit_is_named() -> None:
    state = {
        "brief": Section(BRIEF),
        "decisions": Section("- The agent chose the audit as its main source. " * 2_000),
    }
    with pytest.raises(ContextTooSmall, match="most of them for the decisions and proposals"):
        build_context(records([], state=state), Window(8_192, 2_000))
    with pytest.raises(ContextTooSmall, match="most of them for the instructions and the tools"):
        build_context(records([], tool_tokens=9_000), Window(8_192, 2_000))


def decision(number: int) -> DecisionRow:
    at = datetime(2026, 12, 30, tzinfo=UTC) + timedelta(minutes=number)
    return DecisionRow(job_id="job_1", text=f"Decision {number}", rationale="", by="agent", at=at)


def action(number: int, status: ActionStatus) -> ActionRow:
    return ActionRow(
        id=f"act_{number}",
        job_id="job_1",
        tool="propose_email",
        verb=Verb.SHARE,
        canonical=b"",
        fingerprint="",
        proposed_at=datetime(2026, 12, 30, tzinfo=UTC),
        title=f"Email {number}",
        destination="a@b.example",
        status=status,
    )


def test_the_state_shows_the_newest_decisions_and_says_where_the_others_are() -> None:
    shown = wording.decisions([decision(number) for number in range(1, 201)])
    lines = shown.splitlines()
    assert len(lines) == wording.RECENT_DECISIONS + 1
    assert lines[0] == (
        f"- [{200 - wording.RECENT_DECISIONS} earlier decisions not shown. Call recall with id "
        "decisions to read them.]"
    )
    assert lines[-1] == "- Decision 200 (agent)"
    assert wording.decisions([decision(1)]) == "- Decision 1 (agent)"


def test_the_state_keeps_every_open_proposal_however_many_are_settled() -> None:
    rows = [action(number, ActionStatus.CONFIRMED) for number in range(1, 101)]
    rows.insert(3, action(0, ActionStatus.PROPOSED))
    lines = wording.actions(rows).splitlines()
    assert len(lines) == wording.RECENT_ACTIONS + 2
    assert lines[0].startswith(f"- [{100 - wording.RECENT_ACTIONS} earlier settled proposals")
    assert lines[1] == "- Email 0 to a@b.example: proposed"
    assert lines[-1] == "- Email 100 to a@b.example: confirmed"
