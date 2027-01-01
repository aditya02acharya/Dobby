"""Every kind of deliverable is known wherever one is looked up."""

import pytest

from dobby.checks.material import focus
from dobby.checks.nature import WITHOUT_WORDS, kinds_of
from dobby.contract import DeliverableKind, Used
from dobby.deliverables.formats import (
    ending,
    formats_of,
    is_page,
    safe_filename,
    usually_used,
)
from dobby.prompts.schemas import WantedDeliverable


@pytest.mark.parametrize("kind", DeliverableKind)
def test_every_kind_is_known_everywhere(kind):
    assert focus(kind)
    filename = safe_filename("The result", kind)
    assert ending(filename)
    assert formats_of(kind, filename)
    assert kind in kinds_of(kind, filename)


def test_triage_is_offered_every_kind_but_that_of_older_pages():
    wanted = WantedDeliverable.model_json_schema()["properties"]["kind"]
    assert set(wanted["enum"]) == set(DeliverableKind) - {DeliverableKind.INTERACTIVE}
    assert all(f"{each}" in wanted["description"] for each in wanted["enum"])
    assert "interactive" not in wanted["description"]


@pytest.mark.parametrize(
    ("filename", "used"),
    [
        ("answer.md", Used.HERE), ("plan.html", Used.HERE), ("owl.png", Used.HERE),
        ("sign.pdf", Used.PAPER), ("budget.xlsx", Used.ELSEWHERE), ("matches.ics", Used.ELSEWHERE),
    ],
)  # fmt: skip
def test_a_file_that_nobody_asked_for_says_by_its_name_where_it_is_used(filename, used):
    assert usually_used(filename) == used


def test_a_page_is_known_by_its_file_and_a_site_or_a_layout_is_none():
    assert is_page(DeliverableKind.DOCUMENT, "lesson.html")
    assert is_page(DeliverableKind.ANSWER, "Lesson.HTM")
    assert not is_page(DeliverableKind.DOCUMENT, "lesson.md")
    assert not any(
        is_page(kind, "index.html")
        for kind in (DeliverableKind.SOFTWARE, DeliverableKind.DESIGN, DeliverableKind.SLIDES)
    )


def test_a_page_to_use_is_one_web_page_whose_words_need_no_citation():
    assert safe_filename("What sets the swing?", DeliverableKind.INTERACTIVE).endswith(".html")
    assert DeliverableKind.INTERACTIVE in WITHOUT_WORDS
