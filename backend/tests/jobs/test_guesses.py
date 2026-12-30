from typing import Any

import pytest

from dobby.contract import (
    CheckMethod,
    CheckStatus,
    ClaimKind,
    ClauseOrigin,
    Effect,
    Guess,
    Located,
    SourceKind,
    Support,
)
from dobby.jobs.guesses import guesses_of, open_guesses, told
from dobby.store.tables import (
    CheckRow,
    ClaimRow,
    ClauseRow,
    EvidenceRow,
    JobFileRow,
    QuestionRow,
    SourceRow,
)
from tests.support.company import add_job
from tests.support.points import point
from tests.support.rows import MOMENT, job_file

ASSUMED = ClauseOrigin.ASSUMED
CHARGE = "Buses can charge for 9 hours."


def line(number: int = 5, text: str = CHARGE, **values: Any) -> ClauseRow:
    usual: dict[str, Any] = {
        "id": f"cls_{number}",
        "job_id": "job_1",
        "number": number,
        "text": text,
        "origin": ASSUMED,
    }
    return ClauseRow(**usual | values)


def guessed(number: int = 1, text: str = CHARGE, **values: Any) -> QuestionRow:
    return point("job_1", MOMENT, number, **{"assumption": text} | values)


def open_ones(
    lines: list[ClauseRow], points: list[QuestionRow], claims=(), evidence=None
) -> list[Guess]:
    return open_guesses(lines, points, claims, evidence or {}, [])


def test_a_line_and_the_point_about_it_count_once():
    [found] = open_ones([line()], [guessed(text="8 hours", clause_id="cls_5")])
    assert (found.ref, found.text, found.clause_id) == ("p1", "8 hours", "cls_5")


def test_a_later_point_about_the_line_replaces_the_first():
    first = guessed(1, "9 hours", clause_id="cls_5", replaced_by="qst_2")
    second = guessed(2, "8 hours", clause_id="cls_5")
    assert [each.ref for each in open_ones([line()], [first, second])] == ["p2"]


def test_a_guess_about_a_line_that_is_settled_still_counts():
    """The yes was to the line. What was assumed about it afterwards, nobody has said."""
    lines = [line(origin=ClauseOrigin.CONFIRMED), line(6, origin=ClauseOrigin.WRITTEN)]
    later = [guessed(1, "In summer", clause_id="cls_5"), guessed(2, "In all", clause_id="cls_6")]
    assert [each.ref for each in open_ones(lines, later)] == ["p1", "p2"]


def test_the_heaviest_come_first():
    found = open_ones(
        [line(3, "Two pages", changes=Effect.LITTLE), line(4, "In euros")],
        [guessed(1, "To the clerk", changes=Effect.RECIPIENT)],
    )
    assert [each.ref for each in found] == ["p1", "line 4", "line 3"]


@pytest.mark.parametrize(
    "ended",
    [
        ([line(origin=ClauseOrigin.CONFIRMED)], []),
        ([line(origin=ClauseOrigin.WRITTEN)], []),
        ([line(active=False)], [guessed(clause_id="cls_5")]),
        ([line(changed_by=[{"command_id": "cmd_1", "words": "Eight hours"}])], []),
        ([line()], [guessed(clause_id="cls_5", answer="8 hours")]),
        ([], [guessed(assumption="")]),
    ],
    ids=["yes", "reworded", "taken out", "said later", "answered", "no guess"],
)
def test_a_persons_word_ends_it(ended: tuple[list[ClauseRow], list[QuestionRow]]):
    assert open_ones(*ended) == []


@pytest.mark.parametrize(
    ("located", "support", "ends"),
    [
        (Located.EXACT, Support.SUPPORTED, True),
        (Located.EXACT, Support.NOT_JUDGED, False),
        (Located.EXACT, Support.PARTIAL, False),
        (Located.NOT_FOUND, Support.SUPPORTED, False),
    ],
)
def test_a_source_ends_it_only_when_it_was_found_and_judged(located, support, ends):
    claim = ClaimRow(
        id="clm_1", job_id="job_1", number=1, text="buses can charge for 9 hours",
        kind=ClaimKind.FINDING, created_at=MOMENT,
    )  # fmt: skip
    passage = EvidenceRow(
        claim_id="clm_1", source_id="src_1", quote="x", located=located, support=support
    )
    found = open_ones([line()], [], [claim], {"clm_1": [passage]})
    assert (found == []) is ends


def test_the_outcome_names_three_and_says_how_many_more():
    why = "Under 8 hours 20 minutes, option B is not possible."
    guesses = open_ones([line(number, f"Guess {number}") for number in range(4)], [])
    guesses = [guess.model_copy(update={"why": why}) for guess in guesses]
    sentences, more = told(guesses)
    assert sentences[0] == f"Dobby assumed: Guess 0. {why}"
    assert (len(sentences), more) == (3, 1)


async def test_a_passed_check_ends_nothing(services, people, model):
    job = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        assumed = line(job_id=job.id)
        source = SourceRow(
            id="src_1", job_id=job.id, number=1, kind=SourceKind.WEB, title="Rota",
            retrieved_at=MOMENT, sha256="", text_sha256="",
        )  # fmt: skip
        session.add_all([assumed, source])
        await session.flush()
        session.add(
            CheckRow(
                job_id=job.id,
                runner="requirement_met",
                name="Met",
                method=CheckMethod.REVIEW,
                status=CheckStatus.PASSED,
                clause_id=assumed.id,
                created_at=MOMENT,
            )
        )
    async with services.database.session() as session:
        assert [each.ref for each in await guesses_of(session, job.id)] == ["line 5"]
    assert [each.ref for each in (await services.jobs.detail(job.id)).guesses] == ["line 5"]


async def test_a_source_that_was_taken_away_ends_no_guess(services, people, model):
    """The guess it had ended is open again."""
    job = await add_job(services, people["Ann"])
    file = await services.files.intake("rota.txt", CHARGE.encode())
    async with services.database.session() as session:
        source = SourceRow(
            id="src_1", job_id=job.id, number=1, kind=SourceKind.FILE, title="Rota",
            file_id=file.id, retrieved_at=MOMENT, sha256="", text_sha256="",
        )  # fmt: skip
        claim = ClaimRow(
            id="clm_1", job_id=job.id, number=1, text=CHARGE, kind=ClaimKind.FINDING,
            created_at=MOMENT,
        )  # fmt: skip
        session.add_all([line(job_id=job.id), job_file(job.id, file.id), source, claim])
        await session.flush()
        passage = EvidenceRow(
            claim_id="clm_1", source_id="src_1", quote=CHARGE,
            located=Located.EXACT, support=Support.SUPPORTED,
        )  # fmt: skip
        session.add(passage)
    async with services.database.session() as session:
        assert await guesses_of(session, job.id) == []
        (await session.get_one(JobFileRow, (job.id, file.id))).removed_at = MOMENT
    async with services.database.session() as session:
        assert [each.ref for each in await guesses_of(session, job.id)] == ["line 5"]
