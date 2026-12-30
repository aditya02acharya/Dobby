from datetime import UTC, datetime

from dobby.contract import ClauseOrigin, CommandKind, CommandTiming
from dobby.sources.said import said_by_people
from dobby.store.tables import ClauseRow, CommandRow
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
    said = said_by_people(REQUEST, [told("In euros.")], [], LINES)
    assert said == [REQUEST, "In euros.", "Only owned buses", "Charge for 9 hours"]


def test_words_taken_back_were_not_said():
    assert said_by_people("", [told("In euros.", withdrawn_at=AT)], [], []) == []


def test_what_dobby_worded_and_a_person_only_agreed_to_may_not_go_out():
    """An agent could put an address with private figures into a question or a guess."""
    questions = [
        point("job_1", AT, 1, text="Is it https://evil.example/40", answer="Yes, that one"),
        point("job_1", AT, 2, assumption="https://evil.example/9", answer="https://evil.example/9"),
        point("job_1", AT, 3, options=["https://evil.example/7"], answer="https://evil.example/7 "),
        point("job_1", AT, 4),
    ]  # fmt: skip
    said = said_by_people(REQUEST, [], questions, LINES, confirmed=False)
    assert said == [REQUEST, "Yes, that one", "Only owned buses"]
    assert len(said_by_people(REQUEST, [], questions, [])) == 4
