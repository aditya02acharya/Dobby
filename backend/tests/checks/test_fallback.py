"""What an ended job asks, by code alone. It has to be good enough without any model."""

import random
from collections import Counter

import pytest

from dobby.checks.disclosures import Told
from dobby.checks.fallback import digest_of
from dobby.contract import (
    Act,
    ActionStatus,
    CheckStatus,
    CommandKind,
    CommandStatus,
    CommandTiming,
    Effect,
    EndedBy,
    JobStatus,
    Proof,
)
from dobby.sources.said import PUT_TOGETHER
from dobby.store.tables import AskAnswerRow, CommandRow, QuestionRow
from tests.support.rows import MOMENT

from .left import AboutALine, AboutPermission, Left, SecondOpinion, all_covers, headed

pytestmark = pytest.mark.usefixtures("made_up_words")
FAILED, NOT_POSSIBLE = CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN


def _question(id_: str = "qst_1", **values: object) -> QuestionRow:
    row = QuestionRow(
        id=id_, job_id="job_1", number=1, text="Which date goes to the council?",
        why="The two sources differ.", options=["Autumn 2031", "Early 2032"], asked=True,
        asked_at=MOMENT, changes=Effect.RESULT,
    )  # fmt: skip
    for name, value in values.items():
        setattr(row, name, value)
    return row


def test_what_failed_is_put_right_without_a_question() -> None:
    left = Left()
    row = left.check(
        words="autumn 2031",
        summary="The source says early 2032.",
        plain="The source says early 2032.",
        resolution="this is put right: the date is early 2032",
    )
    digest = digest_of(left.now())
    [entry] = digest.still_to_do
    assert not digest.asks
    assert entry.names == ["autumn 2031"]
    assert entry.does == "The date is early 2032."
    assert entry.note == "The source says early 2032."
    assert entry.covers == [f"check:{row.id}"]
    assert not entry.unchecked


def test_what_was_not_made_is_one_entry_with_the_names_of_the_files() -> None:
    left = Left("Contract", "Costs", "Letter")
    for number in range(31):
        left.check(CheckStatus.NOT_RUN, file=number % 3, ran_at=None)
    for number in range(4):
        left.check(CheckStatus.STALE, file=number % 3)
    [entry] = digest_of(left.now()).still_to_do
    assert entry.unchecked
    assert entry.names == ["Contract", "Costs", "Letter"]
    assert len(entry.covers) == 35
    assert entry.does == (
        "Check “Contract”, “Costs” and “Letter” again. Something has changed since."
    )


def test_what_is_not_here_is_asked_with_the_command_to_try() -> None:
    left = Left()
    proof = Proof(label="To run it yourself", kind="text", content="python forecast.py")
    left.check(
        NOT_POSSIBLE,
        lacks=["numpy"],
        summary="numpy is not here.",
        proofs=[proof.model_dump(mode="json")],
    )
    [question] = digest_of(left.now()).asks
    assert question.text == "Does it work where numpy can be used?"
    assert question.run == "python forecast.py"
    assert [each.act for each in question.answers] == [Act.SETTLE, Act.HAND_OVER, Act.SETTLE]


def test_what_dobby_left_is_asked_with_its_reason() -> None:
    left = Left()
    left.check(summary="The table has no unit.", objection="The offer has none either.")
    [question] = digest_of(left.now()).asks
    assert question.text == "Can “Report” stay like this?"
    assert [each.act for each in question.answers] == [Act.SETTLE, Act.CHANGE]
    assert question.answers[1].does
    assert [each.text for each in question.passages] == ["The offer has none either."]


def test_a_line_that_nobody_could_judge_is_never_minor() -> None:
    left = Left()
    left.check(NOT_POSSIBLE, of=AboutALine(), own_fault=True, summary="It took too long.")
    digest = digest_of(left.now())
    assert not digest.minor
    [question] = digest.asks
    assert question.text == "Is this met: “Gives the opening date”?"
    assert question.clause_ids == ["cls_1"]


def test_that_nobody_else_read_the_whole_is_minor_and_keeps_nothing_open() -> None:
    left = Left()
    row = left.check(NOT_POSSIBLE, of=SecondOpinion(), own_fault=True, summary="No answer.")
    now = left.now()
    digest = digest_of(now)
    assert now.status == JobStatus.COMPLETE
    assert not digest.asks
    assert not digest.still_to_do
    assert [each.covers for each in digest.minor] == [[f"check:{row.id}"]]


def test_an_old_job_that_ended_partial_over_it_can_be_checked_again() -> None:
    left = Left()
    left.check(NOT_POSSIBLE, of=SecondOpinion(), own_fault=True, summary="No answer.")
    [entry] = digest_of(left.now(JobStatus.PARTIAL)).still_to_do
    assert entry.unchecked
    assert entry.does == "Check “Report” again."


def test_two_readings_are_shown_beside_each_other() -> None:
    left = Left()
    left.check(
        NOT_POSSIBLE,
        judged_again=True,
        summary="Two readings came to different answers. One found a fault: It is too long. "
        "The other found none: It is as long as asked.",
    )
    [question] = digest_of(left.now()).asks
    assert [each.text for each in question.passages] == [
        "It is too long.",
        "It is as long as asked.",
    ]


def test_a_question_of_the_agent_keeps_its_words_and_options() -> None:
    left = Left()
    left.rows["questions"] = [_question()]
    [question] = digest_of(left.now()).asks
    assert question.text == "Which date goes to the council?"
    assert [each.label for each in question.answers] == ["Autumn 2031", "Early 2032"]
    left.rows["questions"] = [_question(options=[])]
    [question] = digest_of(left.now()).asks
    assert question.only_they_have_it


@pytest.mark.parametrize(
    ("status", "acts"),
    [
        (ActionStatus.UNKNOWN, [Act.HAPPENED, Act.DID_NOT_HAPPEN]),
        (ActionStatus.PROPOSED, [Act.PROPOSE, Act.SETTLE]),
    ],
)
def test_nobody_but_a_person_says_what_becomes_of_an_action(
    status: ActionStatus, acts: list[Act]
) -> None:
    left = Left()
    left.action(status)
    [question] = digest_of(left.now()).asks
    assert [each.act for each in question.answers] == acts


def test_an_approved_action_is_still_to_be_done() -> None:
    left = Left()
    left.action(ActionStatus.APPROVED, decided_by="Owner")
    digest = digest_of(left.now())
    assert not digest.asks
    assert len(digest.still_to_do) == 1


def test_a_question_is_the_same_before_and_after_the_end_closed_the_action() -> None:
    """The gate decides first, and then nothing can be approved any more."""
    left = Left()
    action = left.action(ActionStatus.PROPOSED)
    [before] = digest_of(left.now()).asks
    action.status, action.finished_at = ActionStatus.VOIDED, MOMENT
    [after] = digest_of(left.now()).asks
    assert before.id == after.id


def test_time_that_is_used_up_is_asked_only_when_something_is_missing() -> None:
    left = Left()
    left.check()
    asked = digest_of(left.now(ended_by=EndedBy.DEADLINE)).asks
    assert [each.act for each in asked[0].answers] == [Act.GO_ON, Act.SETTLE]
    assert not digest_of(Left().now(ended_by=EndedBy.DEADLINE)).asks


def test_other_findings_make_another_question() -> None:
    left = Left()
    row = left.check(objection="It has to be so.")
    [first] = digest_of(left.now()).asks
    [same] = digest_of(left.now()).asks
    row.summary = "Something else."
    [other] = digest_of(left.now()).asks
    assert first.id == same.id != other.id


def test_the_words_of_the_agent_stand_only_where_the_work_cannot_say_it() -> None:
    said = "The forecast is 4 percent too high."
    assert not digest_of(headed(Left().now(), said)).came_of_it
    assert digest_of(headed(Left("One", "Two").now(), said)).came_of_it == said
    changed = Left()
    changed.files[0].base_file_id = "fil_1"
    assert digest_of(headed(changed.now(), said)).came_of_it == said


def test_nothing_is_cut_and_nothing_is_said_of_a_stopped_job() -> None:
    left = Left()
    long = f"The figure differs from the text{' and from the table' * 60}."
    left.check(summary=long, plain=long)
    [entry] = digest_of(left.now()).still_to_do
    assert entry.note == long
    assert "…" not in entry.note
    assert digest_of(left.now(JobStatus.CANCELLED)).model_dump(exclude_defaults=True) == {}


def test_every_open_part_stands_in_one_place_and_only_there() -> None:
    for seed in range(300):
        left = _anything(random.Random(seed))
        now = left.now()
        digest = digest_of(now)
        found = Counter(all_covers(now))
        assert set(found) == now.findings.keys(), f"seed {seed}"
        assert set(found.values()) <= {1}, f"seed {seed}"
        nothing_to_do = not digest.asks and not digest.still_to_do
        assert nothing_to_do == (now.status == JobStatus.COMPLETE), f"seed {seed}"


def _anything(chance: random.Random) -> Left:
    left = Left(*["One", "Two", "Three"][: chance.randint(1, 3)])
    claims = [left.claim(number) for number in range(1, 4)]
    left.claim(4, claims[0])
    for number in range(chance.randint(0, 2)):
        left.conflict(f"cnf_{number}")
    for _ in range(chance.randint(0, 6)):
        status = chance.choice([*CheckStatus])
        left.check(
            status,
            of=chance.choice([None, AboutALine(), AboutPermission(), SecondOpinion()]),
            file=chance.randrange(len(left.files)),
            words=chance.choice(["", "autumn 2031", "opens in autumn", "410 euros"]),
            about=chance.choice([[], ["claim:1"], ["claim:4"], ["conflict:cnf_0"], ["fact:x"]]),
            lacks=chance.choice([[], [], ["numpy"], ["scipy", "numpy"]]),
            objection=chance.choice(["", "", "It has to be so."]),
            own_fault=chance.random() < 0.3,
            judged_again=chance.random() < 0.2,
            waived_by="Owner" if status == CheckStatus.WAIVED else None,
        )
    for _ in range(chance.randint(0, 2)):
        left.action(chance.choice([ActionStatus.UNKNOWN, ActionStatus.PROPOSED]))
    if chance.random() < 0.3:
        left.rows["questions"] = [_question()]
    left.told = [
        Told(f"told:{number}", f"Something {number}.", weighs=chance.random() < 0.5)
        for number in range(chance.randint(0, 3))
    ]
    return left


def test_a_line_of_the_brief_is_put_right_in_its_own_words() -> None:
    left = Left()
    left.check(of=AboutALine())
    [entry] = digest_of(left.now()).still_to_do
    assert entry.does == "Make sure that this holds: “Gives the opening date.”"


def test_what_nobody_took_up_is_named_by_the_decision_and_not_as_dobby_put_it() -> None:
    """The next instruction is made of these words, and would quote the last one whole."""
    left = Left()
    left.check(CheckStatus.COULD_NOT_RUN, words="410 euros a day", lacks=["numpy"])
    [asked] = digest_of(left.now()).asks
    left.rows["ask_answers"] = [
        AskAnswerRow(
            id="ans_1", job_id="job_1", round=0, ask_id=asked.id, answer=None, by="Ann", at=MOMENT,
            asked=asked.model_dump(mode="json"), words="It is 420 euros.", command_id="cmd_1",
        )
    ]  # fmt: skip
    left.rows["instructions"] = [
        CommandRow(
            id="cmd_1", job_id="job_1", number=1, kind=CommandKind.REVISE, by="Ann", at=MOMENT,
            text=f"{PUT_TOGETHER}\n\nDecided:\n- It is 420 euros.", round=1,
            timing=CommandTiming.AFTER_STEP, status=CommandStatus.RECEIVED,
        )
    ]  # fmt: skip
    entries = digest_of(left.now()).still_to_do
    [entry] = [each for each in entries if "matter:said:cmd_1" in each.covers]
    assert "It is 420 euros." in entry.does
    assert PUT_TOGETHER not in entry.does


def test_what_two_checks_say_in_the_same_words_is_one_thing_to_do() -> None:
    left = Left("Report", "Letter")
    price = "this is put right: write the price of a ticket"
    rows = [
        left.check(resolution=price, words="autumn 2031"),
        left.check(resolution=price, file=1),
        left.check(resolution="this is put right: name the company"),
    ]
    first, other = digest_of(left.now()).still_to_do
    assert (first.does, other.does) == ("Write the price of a ticket.", "Name the company.")
    assert first.covers == [f"check:{each.id}" for each in rows[:2]]
    assert len(first.spots) == 1
