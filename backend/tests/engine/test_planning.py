"""What an agent starts from after a cut, for hundreds of random jobs and where it matters most."""

import random
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import pytest

from dobby.core.tokens import message_tokens
from dobby.engine.agreement import KEPT, WORK, Part
from dobby.engine.planning import CutPlan, Ground, Sizes, plan
from dobby.engine.stand_of_work import Known
from dobby.engine.trail import Call
from dobby.engine.view import ContextTooSmall, Stored, Window, build
from dobby.store.tables import MessageKind, ToolCallState

from .test_view import step, told

WORDS = [
    "bus",
    "depot",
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


def render(values: Mapping[str, str]) -> str:
    return "\n\n".join(f"{name}:\n{text}" for name, text in values.items() if text)


def words(chance: random.Random, most: int) -> str:
    return " ".join(chance.choices(WORDS, k=chance.randint(0, most)))


def ground(messages: Sequence[Stored], **changes: Any) -> Ground:
    calls = [
        Call(int(each.ref[1:]), each.position, "open_page", "", ToolCallState.DONE, "", 900)
        for each in messages
        if each.ref
    ]
    values: dict[str, Any] = {
        "binding": [Part("brief", "1. State how many buses are electric.")],
        "kept": [],
        "asked": [],
        "found": [],
        "known": [],
        "calls": calls,
        "earlier_calls": 0,
        "messages": messages,
        "said": {},
        "let_go": frozenset(),
        "fresh": False,
        "sees": True,
    }
    return Ground(**values | changes)


def sizes(window: Window, fixed: int = 1_000) -> Sizes:
    return Sizes(fixed, window.room, min(window.tokens, 200_000), window.tokens)


def shown_after(
    given: Ground, done: CutPlan, window: Window, fixed: int = 1_000
) -> list[dict[str, Any]]:
    """The messages of the next question."""
    position = max((each.position for each in given.messages), default=0) + 1
    start = told(position, done.text, MessageKind.OPENING)
    kept = [each for each in given.messages if each.position >= done.tail_from]
    limit = done.result_limit
    context = build(fixed, start, kept, window, result_limit=limit, model="gateway/model")
    assert context.tokens == pytest.approx(done.tokens, rel=0.01, abs=30)
    return context.messages


def random_job(chance: random.Random) -> list[Stored]:
    messages: list[Stored] = []
    position = 1
    for _ in range(chance.randint(0, 40)):
        if chance.random() < 0.2:
            messages.append(told(position, words(chance, chance.choice([20, 3_000]))))
        else:
            most = chance.choice([10, 200, 9_000])
            results = [words(chance, most) for _ in range(chance.randint(1, 5))]
            arguments = {"text": words(chance, chance.choice([5, 2_000]))}
            messages += step(position, *results, arguments=arguments)
        position = messages[-1].position + 1
    return messages


@pytest.mark.parametrize("seed", range(150))
def test_it_always_fits_and_never_breaks_the_conversation(seed: int) -> None:
    chance = random.Random(seed)
    size = chance.choice([8_192, 16_000, 32_000, 128_000])
    window = Window(size, chance.choice([1_000, size // 4]))
    line = words(chance, 200)
    given = ground(
        random_job(chance),
        binding=[Part("brief", line), Part("said", words(chance, 60), "i1")],
        kept=[Part("kept", words(chance, 900), f"r{n}", group=KEPT) for n in range(3)],
        known=[
            Known("gaps", [words(chance, 50) for _ in range(chance.randint(0, 9))], "checks"),
            Known("claims", [words(chance, 30) for _ in range(200)], "claims"),
        ],
    )
    done = plan(given, sizes(window), render)
    assert done == plan(given, sizes(window), render), "it depends on nothing but its input"
    assert line in done.text
    messages = shown_after(given, done, window)
    assert 1_000 + sum(map(message_tokens, messages)) <= window.room + 30
    _is_acceptable(messages)


def _is_acceptable(messages: list[dict[str, Any]]) -> None:
    """What gateways insist on: every call is answered, and no answer comes without its call."""
    open_calls: list[str] = []
    for message in messages:
        if message["role"] == "tool":
            open_calls.remove(message["tool_call_id"])
        else:
            assert not open_calls
            open_calls += [call["id"] for call in message.get("tool_calls") or []]
    assert not open_calls
    assert messages[0]["role"] == "user"


def test_the_last_step_stays_and_the_steps_before_it_become_lines() -> None:
    messages = [each for n in range(12) for each in step(1 + n * 2, f"Result {n}. " * 1_500)]
    window = Window(64_000, 4_000)
    done = plan(ground(messages), sizes(window), render)
    shown = shown_after(ground(messages), done, window)
    results = [each["content"] for each in shown if each["role"] == "tool"]
    assert results[-1].startswith("Result 11.")
    assert "r2 open_page" in done.text
    assert "r24 open_page" not in done.text, "it is still there"
    assert done.tokens < window.room * 0.5


def test_people_who_said_too_much_are_told_and_nothing_is_dropped() -> None:
    said = [Part("said", "Every word counts. " * 250, f"i{n}") for n in range(5)]
    with pytest.raises(ContextTooSmall) as stopped:
        plan(ground([], binding=said), sizes(Window(8_192, 2_000)), render)
    assert stopped.value.said > 0.6
    with pytest.raises(ContextTooSmall) as stopped:
        plan(ground([]), sizes(Window(8_192, 2_000), fixed=5_500), render)
    assert not stopped.value.said, "it is not what they said"


def test_what_nobody_has_read_yet_is_shown_whole_after_a_long_way() -> None:
    """Whoever reads "Checks found problems" and not which hands the same work in again."""
    old = [each for n in range(12) for each in step(1 + n * 2, "Harrow Lane. " * 300)]
    found = "Checks found problems. " + "Line 3 has no source. " * 60
    messages = [*old, *step(25, "Handed in."), told(27, found)]
    window = Window(8_192, 2_000)
    given = ground(messages)
    shown = shown_after(given, plan(given, sizes(window), render), window)
    assert found in str(shown[-1]["content"])


def test_a_whole_document_in_one_step_is_shortened_only_as_far_as_it_must_be() -> None:
    text = "The depot in Mill Road opens in May. " * 2_000
    window = Window(32_000, 8_000)
    given = ground(step(1, text))
    shown = shown_after(given, plan(given, sizes(window), render), window)
    result = shown[-1]["content"]
    assert "recall with id r2" in result
    assert 7_000 < message_tokens(shown[-1]) <= 8_100, "a quarter of the window"


def test_a_long_answer_of_the_agent_does_not_push_out_what_its_calls_brought() -> None:
    """Some models think aloud for pages. Without the results they would ask for them again."""
    given = ground(step(1, "Depot 7 has 16 buses. " * 5, text="Let me think about this. " * 1_200))
    window = Window(32_000, 8_000)
    shown = shown_after(given, plan(given, sizes(window, 12_000), render), window, 12_000)
    assert "Depot 7 has 16 buses." in str(shown[-1]["content"])
    assert "Let me think" in str(shown[-2]["content"])


def test_a_fresh_start_has_no_pictures_of_the_steps_before_it() -> None:
    parts = [
        {"type": "text", "text": "Pictures from the results above:"},
        {"type": "image_url", "image_url": {"url": "dobby-picture:image/png;0"}},
    ]
    picture = replace(told(3, "", MessageKind.RESULT), raw={"role": "user", "content": parts})
    given = ground([*step(1, "It follows."), picture, told(4, "New instruction.")], fresh=True)
    window = Window(32_000, 8_000)
    shown = shown_after(given, plan(given, sizes(window), render), window)
    assert "New instruction." in str(shown)
    assert "Pictures from the results" not in str(shown)


def test_a_long_result_gives_way_and_short_ones_stay_whole() -> None:
    sizes_of = (5_000, 90, 1_600, 1_600)
    given = ground(step(1, *("May. " * (size // 2) for size in sizes_of)))
    window = Window(16_000, 6_700)
    shown = shown_after(given, plan(given, sizes(window), render), window)
    long, *short = [each["content"] for each in shown if each["role"] == "tool"]
    assert not any("Shortened" in each for each in short)
    assert "Shortened" in long
    assert message_tokens({"role": "tool", "content": long}) > 1_600


def test_new_results_are_still_read_where_people_have_said_much() -> None:
    said = [Part("said", "Every word counts here. " * 100, f"i{n}") for n in range(20)]
    done_before = [Call(n, n, "open_page", "", ToolCallState.DONE, "", 900) for n in range(1, 900)]
    results = step(901, *["May was dry. " * 900] * 5, text="Now I look at five pages at once. " * 9)
    given = ground(results, binding=said, calls=done_before)
    window = Window(32_768, 8_192)
    done = plan(given, sizes(window, fixed=7_700), render)
    shown = shown_after(given, done, window, fixed=7_700)
    assert sum(each["role"] == "tool" for each in shown) == 5


def test_what_the_checks_found_is_not_said_twice() -> None:
    summary = "The table omits depot 7, which the request names."
    known = [Known("gaps", [f"- Every depot in a.md: {summary}"], "checks")]
    messages = [
        *step(1, "Handed in."),
        told(3, f"Checks found problems.\n1. Every depot: {summary}"),
    ]
    given = ground(messages, known=known)
    assert summary not in plan(given, sizes(Window(32_000, 8_000)), render).text
    later = replace(given, messages=[*messages, *step(4, "Changed.")])
    assert summary in plan(later, sizes(Window(32_000, 8_000)), render).text


def test_what_was_let_go_leaves_with_the_steps_before_it() -> None:
    messages = [each for n in range(4) for each in step(1 + n * 2, f"Result {n}. " * 200)]
    window = sizes(Window(200_000, 16_000))
    whole = plan(ground(messages), window, render)
    assert whole.tail_from == 1
    without = plan(ground(messages, let_go=frozenset({"r4"})), window, render)
    assert without.tail_from == 5
    assert "r4 open_page" in without.text


def test_what_is_kept_gives_way_to_what_people_said_and_the_agent_hears_of_it() -> None:
    kept = [Part("kept", f"Table {n}. " * 300, f"r{n}", group=KEPT) for n in range(3)]
    said = [Part("said", "Every word counts. " * 500, "i1")]
    given = ground([], binding=said, kept=kept, asked=["r0", "r1", "r2"])
    done = plan(given, sizes(Window(8_192, 2_000)), render)
    assert "Every word counts." in done.text
    assert re.search(r"dropped:\nr0, r1", done.text)
    assert [part.ref for part in done.parts if part.group == KEPT] == ["r2"]


def test_a_very_long_job_is_planned_in_an_instant() -> None:
    """In a thread, which shares the interpreter with everything else a worker does."""
    messages = [each for n in range(1_500) for each in step(1 + n * 2, "Result. " * 400)]
    known = [Known("claims", [f"- Claim {n} about the depots" for n in range(400)], "claims")]
    given = ground(messages, known=known)
    before = time.process_time()
    plan(given, sizes(Window(200_000, 16_000)), render)
    assert time.process_time() - before < 0.5


def test_the_parts_say_what_is_in_view_and_why() -> None:
    kept = [Part("kept", "A table.", "r40", "run_code", "for the summary", KEPT)]
    done = plan(ground(step(1, "Read."), kept=kept), sizes(Window(32_000, 8_000)), render)
    rows = {row["ref"]: row for row in (part.as_row() for part in done.parts)}
    assert rows["r40"]["why"] == "for the summary"
    assert rows["r40"]["group"] == KEPT
    assert "r2" in rows
    assert not [row for row in rows.values() if row["group"] == WORK]
