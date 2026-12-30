"""Every kind of deliverable is known wherever one is looked up."""

import pytest

from dobby.checks.material import focus
from dobby.checks.nature import WITHOUT_WORDS, kinds_of
from dobby.contract import DeliverableKind, MemoryKind, MemoryStatus
from dobby.deliverables.formats import ending, formats_of, safe_filename
from dobby.learning.recall import match
from dobby.prompts.schemas import WantedDeliverable
from dobby.store.tables import MemoryRow
from tests.support.rows import MOMENT


@pytest.mark.parametrize("kind", DeliverableKind)
def test_every_kind_is_known_everywhere(kind):
    assert focus(kind)
    filename = safe_filename("The result", kind)
    assert ending(filename)
    assert formats_of(kind, filename)
    assert kind in kinds_of(kind, filename)
    described = WantedDeliverable.model_json_schema()["properties"]["kind"]["description"]
    assert kind.value in described
    memory = MemoryRow(
        kind=MemoryKind.PREFERENCE,
        status=MemoryStatus.ACTIVE,
        text="x",
        origin="person",
        applies_to=kind.value,
        created_at=MOMENT,
        updated_at=MOMENT,
    )
    assert match(memory, "Do it.", [kind])


def test_a_page_to_use_is_one_web_page_whose_words_need_no_citation():
    assert safe_filename("What sets the swing?", DeliverableKind.INTERACTIVE).endswith(".html")
    assert DeliverableKind.INTERACTIVE in WITHOUT_WORDS
