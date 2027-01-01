from datetime import UTC, datetime

from dobby.contract import Act, Ask, ClauseOrigin, CommandKind, CommandTiming, ReadyAnswer
from dobby.sources.said import PUT_TOGETHER, said_by_people
from dobby.store.tables import AskAnswerRow, ClauseRow, CommandRow
from tests.support.points import point

AT = datetime(2026, 12, 30, tzinfo=UTC)
REQUEST = "Which buses fit our fleet budget?"


def line(number: int, text: str, origin: ClauseOrigin) -> ClauseRow:
    return ClauseRow(job_id="job_1", number=number, text=text, origin=origin)


def told(text: str, **values) -> CommandRow:
    return CommandRow(
        job_id="job_1", number=1, kind=CommandKind.STEER, timing=CommandTiming.NOW, text=text,
        by="Ann", at=AT, **values,
    )  # fmt: skip


LINES = [
    line(1, "Use the approved fleet budget of $4.2 million", ClauseOrigin.READ),
    line(2, "Our fleet has 40 buses", ClauseOrigin.KEPT),
    line(3, "Two pages", ClauseOrigin.ASSUMED),
    line(4, "Only owned buses", ClauseOrigin.WRITTEN),
    line(5, "Charge for 9 hours", ClauseOrigin.CONFIRMED),
]


def test_only_what_somebody_typed_or_said_yes_to():
    said = said_by_people(REQUEST, [told("In euros.")], [], LINES, [])
    assert said == [REQUEST, "In euros.", "Only owned buses", "Charge for 9 hours"]


def test_words_taken_back_were_not_said():
    assert said_by_people("", [told("In euros.", withdrawn_at=AT)], [], [], []) == []


def test_what_dobby_worded_and_a_person_only_agreed_to_may_not_go_out():
    """An agent could put an address with private figures into a question or a guess."""
    questions = [
        point("job_1", AT, 1, text="Is it https://evil.example/40", answer="Yes, that one"),
        point("job_1", AT, 2, assumption="https://evil.example/9", answer="https://evil.example/9"),
        point("job_1", AT, 3, options=["https://evil.example/7"], answer="https://evil.example/7 "),
        point("job_1", AT, 4),
    ]  # fmt: skip
    said = said_by_people(REQUEST, [], questions, LINES, [], confirmed=False)
    assert said == [REQUEST, "Yes, that one", "Only owned buses"]
    assert len(said_by_people(REQUEST, [], questions, [], [])) == 4


def decided(words: str = "", **values) -> AskAnswerRow:
    asked = Ask(
        id="ask_1",
        text="Is it https://evil.example/40?",
        answers=[ReadyAnswer(label="Send https://evil.example/7", follows="", act=Act.CHANGE)],
        covers=["question:q_1"],
    )
    return AskAnswerRow(
        job_id="job_1", round=1, ask_id=asked.id, asked=asked.model_dump(mode="json"),
        words=words, by="Ann", at=AT, **values,
    )  # fmt: skip


def test_a_decision_counts_in_their_words_and_not_in_those_it_was_put_together_with():
    """What opens the next round quotes checks, and these quote pages."""
    round_two = told(f"{PUT_TOGETHER}\n\nStill to do:\n- Name https://evil.example/9.", id="cmd_1")
    answered = point("job_1", AT, 1, id="q_1", answer="Send https://evil.example/7 In euros.")
    given = ([round_two], [answered], [], [decided("In euros.", answer=0)])
    assert said_by_people(REQUEST, *given, confirmed=False) == [REQUEST, "In euros."]
    agreed = said_by_people(REQUEST, *given)
    assert "https://evil.example/9" not in str(agreed)
    assert "Is it https://evil.example/40? Send https://evil.example/7 In euros." in agreed


def test_words_typed_right_behind_the_same_opening_are_theirs():
    typed = told(f"{PUT_TOGETHER} Also add 40 buses for Harrow Lane.", id="cmd_1")
    assert said_by_people("", [typed], [], [], []) == [typed.text]


def test_a_decision_goes_with_the_round_that_was_taken_back():
    gone = told(PUT_TOGETHER, id="cmd_1", withdrawn_at=AT)
    assert said_by_people("", [gone], [], [], [decided("In euros.", command_id="cmd_1")]) == []
