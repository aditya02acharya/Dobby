"""What is read out of the page tool's answer, and which source numbers lead nowhere."""

import io
import json
import time
from typing import Any

import pytest
from PIL import Image

from dobby.deliverables.page_look import NotLookedAt, Sheets, look_at_page
from dobby.deliverables.page_sources import unknown_sources
from dobby.deliverables.page_states import states_of
from dobby.sandbox.models import ChangedFile, ExecResult


def png(wide: int = 20, high: int = 20) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (wide, high), "white").save(out, "PNG")
    return out.getvalue()


class Says:
    """A sandbox in which the tool printed this and left these files."""

    def __init__(self, stdout: str, files: dict[str, bytes] | None = None, **result: Any) -> None:
        self.files, self.discarded = files or {}, list[str]()
        changed = [ChangedFile(path=each, change="created") for each in self.files]
        values: dict[str, Any] = {"run_id": "r", "exit_code": 0, "stderr": ""}
        self.result = ExecResult(stdout=stdout, changed_files=changed, **values | result)

    async def put(self, *_: Any) -> None: ...

    async def exec(self, *_: Any, **__: Any) -> ExecResult:
        return self.result

    async def get(self, _: str, name: str) -> bytes:
        return self.files[name]

    async def discard(self, space: str) -> None:
        self.discarded.append(space)


async def test_faults_remarks_sheets_and_pictures_are_told_apart() -> None:
    sandbox: Any = Says(
        "MEND: the script failed: PRINTED is\nnot defined\n"
        "LOOK AT: the map changes nothing\n"
        "PRINTED: page-print.pdf, 2 sheets of 210 by 297 mm\n"
        "LOOK AT: page-1440.png, page-390.png",
        {
            "page-1440.png": png(1440, 5_000),
            "page-390.png": png(),
            "page-print-10.png": b"ten",
            "page-print-2.png": b"two",
        },
        exit_code=1,
    )
    look = await look_at_page(sandbox, b"<p>")
    assert look.mend == ("the script failed: PRINTED is not defined",)
    assert look.look_at == ("the map changes nothing",)
    assert look.sheets == Sheets(2, 210, 297)
    assert look.printed == (b"two", b"ten")
    assert [shows for shows, _ in look.pictures] == [
        "on a wide screen, as it opens, part 1 from the top",
        "on a wide screen, as it opens, part 2 from the top",
        "sheet 1 as it is printed",
        "sheet 2 as it is printed",
        "on a phone, as it opens",
    ]
    assert len(sandbox.discarded) == 1


async def test_no_picture_is_no_remark() -> None:
    sandbox: Any = Says("MEND: The page does not answer\nLOOK AT: \n", exit_code=1)
    assert (await look_at_page(sandbox, b"<p>")).look_at == ()


@pytest.mark.parametrize(
    "sandbox",
    [
        Says("", exit_code=1, stderr="No module named dobby_check"),
        Says("", exit_code=0),
        Says("MEND: one", exit_code=0),
        Says("LOOK AT: page-1440.png", exit_code=1),
        Says("LOOK AT: page-1440.png", exit_code=0, timed_out=True),
    ],
)
async def test_an_answer_that_does_not_add_up_says_nothing_about_the_page(sandbox: Any) -> None:
    with pytest.raises(NotLookedAt):
        await look_at_page(sandbox, b"<p>")
    assert len(sandbox.discarded) == 1


def test_a_source_number_has_to_name_a_claim_or_a_source_of_the_page() -> None:
    page = (
        b'<p data-c="c1 c7">a</p><p data-c=\'s2\'>b</p><p data-c="lost">c</p>'
        b'<script type="application/json" id="sources">{"s2": {"title": "T"}}</script>'
        b"""<script>x = '<i data-c="' + id + '">'</script>"""
    )
    assert unknown_sources(page, {1}) == ["c7", "lost"]
    assert unknown_sources(page.replace(b"lost", b"c1"), {1, 7}) == []


def test_the_states_of_a_page_name_what_was_chosen() -> None:
    page = (
        '<script>const worked_out = {"fields":[["order",[0,10,20]],["rain",[false,true]]],'
        '"names":["bake"],"rows":[[1],[2],[3],[4],[null],["6 \\u003c 7"]]}</script>'
    )
    lines = states_of(page).splitlines()
    assert lines[0] == "order=0, rain=false: bake=1"
    assert lines[3] == "order=10, rain=true: bake=4"
    assert lines[4:] == [
        "order=20, rain=false: bake=nothing",
        'order=20, rain=true: bake="6 < 7"',
    ]
    assert states_of("<p>") == states_of("<script>const worked_out = {}</script>") == ""


def test_of_many_states_the_ends_are_always_among_those_shown() -> None:
    rows = ",".join(f"[{n}]" for n in range(1_000))
    page = (
        '<script>const worked_out = {"fields":[["n",['
        + ",".join(map(str, range(1_000)))
        + ']]],"names":["is"],"rows":['
        + rows
        + "]}</script>"
    )
    first, *lines = states_of(page).splitlines()
    assert first.startswith("1000 states in all.")
    assert lines[0] == "n=0: is=0"
    assert lines[-1] == "n=999: is=999"
    assert len(lines) < 30


async def test_a_picture_too_large_to_open_hides_neither_faults_nor_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sandbox: Any = Says(
        "MEND: one\nLOOK AT: page-1440.png, page-390.png",
        {"page-1440.png": png(200, 20), "page-390.png": png()},
        exit_code=1,
    )
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1_000)  # twice as many are refused
    look = await look_at_page(sandbox, b"<p>")
    assert look.mend == ("one",)
    assert [shows for shows, _ in look.pictures] == ["on a phone, as it opens"]


@pytest.mark.parametrize(
    "page",
    [
        b'<!-- <p data-c="c9"> --><p>Say</p>',
        b"<pre>Write data-c='c9' there</pre>",
        b"<textarea><p data-c='c9'></textarea>",
        b'<p data-c="a&amp;b"></p><script id="sources">{"a&b": {}}</script>',
    ],
)
def test_only_elements_of_the_page_name_sources(page: bytes) -> None:
    assert unknown_sources(page, ()) == []


def test_sources_nested_without_end_are_none() -> None:
    page = b'<p data-c="s1"></p><script id="sources">' + b'{"s1":' * 200_000 + b"</script>"
    assert unknown_sources(page, ()) == ["s1"]


@pytest.mark.parametrize("start", [b"<script ", b"<script>", b'<p data-c="', b"<!--", b"<"])
def test_a_page_of_loose_ends_takes_no_time(start: bytes) -> None:
    began = time.monotonic()
    unknown_sources(start * 100_000, ())
    assert time.monotonic() - began < 10  # it was minutes


def test_a_table_that_does_not_add_up_is_not_set_out() -> None:
    fields = [[name, list(range(1_000))] for name in "abcdef"]  # no memory holds them all
    table = json.dumps({"fields": fields, "names": ["x"], "rows": [[1]]})
    assert states_of(f"<script>const worked_out = {table}</script>") == ""
    assert states_of(f"<script>const worked_out = {'[' * 200_000}</script>") == ""
