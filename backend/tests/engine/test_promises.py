"""What a model says about files, held against the files and against what a person chose."""

from typing import Any

import pytest

from dobby.contract import ClauseOrigin, DeliverableKind, JobMode, MaterialUse, Receipt, UseOrigin
from dobby.engine.first_brief import is_polite, line_with
from dobby.engine.promises import is_use_said, is_work, promises, suggested_uses
from dobby.jobs.stated_limits import ReadLimits, read_limits
from dobby.prompts.schemas import SuggestedUse, Triage, WantedDeliverable
from dobby.sources.material_rows import Item
from dobby.store.tables import ClauseRow, FileRow, JobFileRow
from tests.support.rows import MOMENT

FACTS, CHANGE, LOOK = MaterialUse.FACTS, MaterialUse.CHANGE, MaterialUse.LOOK
CHOSEN, DEFAULT = UseOrigin.CHOSEN, UseOrigin.DEFAULT
NO_LIMITS = ReadLimits([], [])


def item(letter: str, name: str, use: MaterialUse = FACTS, origin: UseOrigin = DEFAULT) -> Item:
    file = FileRow(
        id=f"fil_{letter}", name=name, media_type="x", size_bytes=1, sha256="0", uploaded_at=MOMENT
    )
    row = JobFileRow(
        job_id="job_1", file_id=file.id, letter=letter, path=name, use=use, use_origin=origin,
        added_at=MOMENT,
    )  # fmt: skip
    return Item(row, file, Receipt())


def triage(*deliverables: WantedDeliverable, **more: Any) -> Triage:
    values: dict[str, Any] = {"mode": JobMode.SUBSTANTIAL, "title": "Work"} | more
    return Triage(deliverables=list(deliverables), **values)


def wanted(kind: DeliverableKind = DeliverableKind.DOCUMENT, **more: Any) -> WantedDeliverable:
    return WantedDeliverable(kind=kind, title=more.pop("title", "Result"), **more)


def test_a_use_is_taken_from_triage_only_where_nobody_chose_one() -> None:
    files = [item("A", "a.pdf"), item("B", "b.pptx", FACTS, CHOSEN), item("C", "c.pdf")]
    found = triage(
        uses=[
            SuggestedUse(letter="a.", use=MaterialUse.BACKGROUND),
            SuggestedUse(letter="B", use=LOOK),
            SuggestedUse(letter="C", use=FACTS),  # it has it already
            SuggestedUse(letter="Z", use=LOOK),
        ]
    )
    assert suggested_uses(found, files) == [(files[0], MaterialUse.BACKGROUND)]


def test_only_a_file_that_can_have_a_look_is_hidden_for_it() -> None:
    files = [item("A", "report.pdf"), item("B", "notes.txt"), item("C", "deck.pptx")]
    found = triage(uses=[SuggestedUse(letter=each, use=LOOK) for each in "ABC"])
    assert suggested_uses(found, files) == [(files[2], LOOK)]


@pytest.mark.parametrize(
    ("words", "is_said"),
    [
        ("Use B as background", True),
        ("the handbook only as background", True),
        ("as background", False),  # of which file?
        ("Use C as background", False),
        ("Take B for what it is", False),  # not in the request
        ("", False),
    ],
)
def test_a_use_that_the_person_wrote_is_no_assumption(words: str, is_said: bool) -> None:
    request = "Sum up A. Use B as background. I mean the handbook only as background."
    files = [item("A", "a.pdf"), item("B", "Handbook.pdf")]
    use = SuggestedUse(letter="B", use=MaterialUse.BACKGROUND, words=words)
    found = triage(uses=[use])
    assert is_use_said(found, files[1], use.use, files, request) == is_said


@pytest.mark.parametrize(
    ("request_text", "words", "binds"),
    [
        ("Mark the essays by B.", "Mark the essays by B", True),
        ("Follow the rules in B, please.", "follow the rules in B", True),
        ("Schreibe es und halte dich an die Regeln in B.", "halte dich an die Regeln in B", True),
        ("Corrige la carta siguiendo las normas de B.", "siguiendo las normas de B", True),
        ("Relis A selon le guide B.", "selon le guide B", True),
        # It is named, and nobody asks to be held to it.
        ("Sum up the marking scheme B.", "Sum up the marking scheme B", False),
        ("Summarise the following rules, B.", "Summarise the following rules, B", False),
        ("Fasse die Richtlinien in B zusammen.", "Fasse die Richtlinien in B zusammen", False),
        ("Do not follow the rules in B.", "follow the rules in B", False),
        ("Do not follow the rules in B.", "Do not follow the rules in B", False),
    ],
)
def test_rules_bind_only_where_the_words_ask_for_it(
    request_text: str, words: str, binds: bool
) -> None:
    files = [item("A", "essay.pdf"), item("B", "scheme.pdf")]
    found = triage(uses=[SuggestedUse(letter="B", use=MaterialUse.FOLLOW, words=words)])
    assert is_use_said(found, files[1], MaterialUse.FOLLOW, files, request_text) is binds


def test_a_file_that_a_deliverable_changes_is_there_to_be_changed() -> None:
    files = [item("A", "app.py"), item("B", "deck.pptx")]
    found = triage(
        wanted(DeliverableKind.SOFTWARE, changes="A"), wanted(DeliverableKind.SLIDES, look="B")
    )
    assert suggested_uses(found, files) == [(files[0], CHANGE), (files[1], LOOK)]


def test_a_promise_names_only_files_that_exist_and_have_that_use() -> None:
    files = [item("A", "app.py", CHANGE), item("B", "b.pdf"), item("C", "deck.pptx", LOOK)]
    [first] = promises(
        triage(
            wanted(
                DeliverableKind.SOFTWARE,
                changes="A",
                repairs=True,
                look="B",
                covers=["B", "C", "Q"],
            )
        ),
        files,
    )
    assert (first.base, first.repairs, first.filename) == (files[0], True, "app.py")
    assert first.look is None, "B is there for its facts"
    assert first.covers == (files[1],), "the words of a look are not covered"


def test_nothing_is_repaired_without_something_to_change() -> None:
    [only] = promises(triage(wanted(repairs=True, changes="A")), [item("A", "a.docx")])
    assert (only.base, only.repairs) == (None, False)


def test_what_triage_forgets_is_added_where_only_one_reading_is_possible() -> None:
    files = [item("A", "report.docx", CHANGE, CHOSEN), item("B", "deck.potx", LOOK, CHOSEN)]
    found = triage(
        wanted(DeliverableKind.SLIDES, title="Deck"), wanted(title="Report"), wanted(title="Note")
    )
    deck, report, note = promises(found, files)
    assert (deck.base, deck.look) == (None, files[1])
    assert (report.base, report.look) == (files[0], None)
    assert (note.base, note.look) == (None, None)


def test_two_decks_leave_open_which_one_gets_the_look() -> None:
    files = [item("A", "deck.pptx", LOOK, CHOSEN)]
    slides = DeliverableKind.SLIDES
    found = triage(wanted(slides, title="One"), wanted(slides, title="Two"))
    assert [each.look for each in promises(found, files)] == [None, None]


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("app.zip", DeliverableKind.SOFTWARE),
        ("deck.pptx", DeliverableKind.SLIDES),
        ("terms.docx", DeliverableKind.DOCUMENT),
        ("costs.xlsx", DeliverableKind.SPREADSHEET),
    ],
)
def test_without_a_promise_a_changed_copy_is_what_its_original_is(
    name: str, kind: DeliverableKind
) -> None:
    [only] = promises(triage(), [item("A", name, CHANGE)])
    assert (only.kind, only.filename) == (kind, name)


def test_a_question_becomes_work_when_it_cannot_be_one_short_answer() -> None:
    def direct(*deliverables: WantedDeliverable) -> Triage:
        return triage(*deliverables, mode=JobMode.DIRECT)

    assert not is_work(direct(wanted(DeliverableKind.ANSWER)), NO_LIMITS, [item("A", "a.pdf")])
    assert is_work(direct(), NO_LIMITS, [item("A", "app.py", CHANGE)])
    assert is_work(direct(wanted(title="One"), wanted(title="Two")), NO_LIMITS, [])
    assert is_work(direct(wanted(DeliverableKind.PROCESS)), NO_LIMITS, [])
    limit = {"field": "budget_usd", "value": "2", "words": "at most $2"}
    stated = triage(limits=[limit]).limits
    assert is_work(direct(), read_limits(stated, "What is this? Spend at most $2."), [])


def test_an_amount_does_not_stand_in_a_longer_number() -> None:
    texts = ("It has 15 pages", "Spend at most $5")
    lines = [
        ClauseRow(job_id="job_1", number=n, text=text, origin=ClauseOrigin.READ)
        for n, text in enumerate(texts, start=1)
    ]
    assert line_with("$5", lines) is lines[1]


@pytest.mark.parametrize(
    ("words", "polite"),
    [
        ("Hi", True),
        ("Hi there!", True),
        ("Thank you very much in advance.", True),
        ("Hallo zusammen,", True),
        ("Vielen Dank im Voraus, viele Grüße", True),
        ("Merci d'avance", True),
        ("Thank the donors in the first line", False),
        ("Please add a table", False),
        ("Dear parents, in the greeting", False),
        ("", False),
    ],
)
def test_a_greeting_is_told_from_a_wish(words: str, polite: bool) -> None:
    assert is_polite(words) is polite
