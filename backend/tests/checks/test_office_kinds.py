"""Templates, slide shows and files with macros, which are the same inside as the ordinary ones."""

import pytest

from dobby.checks.deck import read_deck
from dobby.checks.nature import kinds_of
from dobby.checks.opening import trouble
from dobby.contract import CheckStatus, DeliverableKind
from dobby.deliverables.exports.packages import read_package, write_package
from dobby.deliverables.formats import formats_of
from tests.support import documents

from .world import World, workbook

_SHEETS = "vnd.openxmlformats-officedocument.presentationml"
_WORDS = "vnd.openxmlformats-officedocument.wordprocessingml"
TYPES = {
    ".docx": f"{_WORDS}.document.main",
    ".dotx": f"{_WORDS}.template.main",
    ".docm": "vnd.ms-word.document.macroEnabled.main",
    ".dotm": "vnd.ms-word.template.macroEnabledTemplate.main",
    ".pptx": f"{_SHEETS}.presentation.main",
    ".potx": f"{_SHEETS}.template.main",
    ".ppsx": f"{_SHEETS}.slideshow.main",
    ".pptm": "vnd.ms-powerpoint.presentation.macroEnabled.main",
    ".potm": "vnd.ms-powerpoint.template.macroEnabled.main",
    ".ppsm": "vnd.ms-powerpoint.slideshow.macroEnabled.main",
}


def _file(ending: str) -> tuple[bytes, DeliverableKind]:
    is_deck = ending.startswith(".p")
    files = read_package(documents.slides() if is_deck else documents.word_saying("Costs rise."))
    usual = TYPES[".pptx" if is_deck else ".docx"].encode()
    types = files["[Content_Types].xml"]
    assert usual in types
    files["[Content_Types].xml"] = types.replace(usual, TYPES[ending].encode())
    kind = DeliverableKind.SLIDES if is_deck else DeliverableKind.DOCUMENT
    return write_package(files), kind


@pytest.mark.parametrize("ending", TYPES)
def test_every_ending_of_office_is_opened(ending: str) -> None:
    data, kind = _file(ending)
    assert trouble(f"a{ending}", data, kind) is None
    assert kind in kinds_of(DeliverableKind.SOFTWARE, f"a{ending}")
    assert formats_of(kind, f"a{ending}") == [ending[1:], "pdf"]
    if kind == DeliverableKind.SLIDES:
        assert len(read_deck(data)) == 2


@pytest.mark.parametrize(
    ("inside", "name", "found"),
    [
        (".dotx", ".docx", "inside it is a template"),
        (".potx", ".pptx", "inside it is a template"),
        (".docm", ".docx", "inside it is a file with macros"),
        (".pptx", ".pptm", "inside it is not a file with macros"),
        (".pptx", ".potx", "inside it is not a template"),
        (".ppsx", ".pptx", ""),  # PowerPoint opens either under both names
    ],
)
def test_a_file_that_office_refuses_for_its_name(inside: str, name: str, found: str) -> None:
    data, kind = _file(inside)
    assert found in (trouble(f"a{name}", data, kind) or "")
    assert bool(found) == bool(trouble(f"a{name}", data, kind))


def test_a_workbook_that_was_saved_without_its_macros() -> None:
    data = workbook({"A1": 1})
    assert trouble("a.xlsx", data, DeliverableKind.SPREADSHEET) is None
    problem = trouble("a.xlsm", data, DeliverableKind.SPREADSHEET)
    assert "inside it is not a file with macros" in (problem or "")


@pytest.mark.parametrize("ending", [".potx", ".ppsm", ".docm", ".dotx"])
async def test_a_result_with_such_an_ending_is_read_and_can_be_downloaded(
    world: World, ending: str
) -> None:
    data, kind = _file(ending)
    await world.job(clauses=["Says that costs rise"])
    made = await world.deliver(data, kind=kind, filename=f"costs{ending}")
    deliverables = world.services.deliverables
    assert "Costs rise" in await deliverables.text(world.job_id, made, 1)
    assert (await world.run())["file_opens"].status == CheckStatus.PASSED
    # The label "not complete" is written into it.
    file = await deliverables.export(made, 1, ending[1:])
    marked = read_package(await world.services.blobs.get(file.sha256))
    assert TYPES[ending].encode() in marked["[Content_Types].xml"]
    assert file.filename.endswith(ending)
