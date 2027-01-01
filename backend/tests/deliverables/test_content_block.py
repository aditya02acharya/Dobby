"""What an interactive page says about itself, and which of its code is its own."""

import json
import time
from pathlib import Path

import pytest
from mock_gateway.scenarios.lesson import QUESTIONS, page

from dobby.core.errors import Invalid
from dobby.core.preview_policy import FRAME
from dobby.deliverables import libraries
from dobby.deliverables.content_block import content_of, number_in, own_code
from dobby.deliverables.preview import leads_to, prepared, script

_ROOT = Path(__file__).parents[3]
SHELF = _ROOT / "sandbox" / "shelf" / "libraries.json"
SHEET = _ROOT / "frontend" / "src" / "views" / "job" / "sheet" / "SiteSheet.tsx"


def with_block(items: list[dict], **about: str) -> str:
    block = json.dumps({"dobby": 1, "items": items} | about)
    return f'<script id="content" type="application/json">{block}</script>'


def test_the_questions_of_a_page() -> None:
    content = content_of(page())
    assert content is not None
    assert [each.id for each in content.questions] == [each["id"] for each in QUESTIONS]
    assert content.audience == "Children of ten to twelve"
    assert content.model_dump(mode="json")["for"] == content.audience


def test_pages_without_one() -> None:
    assert content_of("<p>Hello</p>") is None
    assert content_of('<script type="application/json" id="contents">{}</script>') is None


CHOICE = {"id": "q1", "kind": "choice", "ask": "?", "options": ["a", "b"], "answer": ["a"]}


@pytest.mark.parametrize(
    ("item", "said"),
    [
        (CHOICE | {"answer": ["c"]}, "not one of its `options`"),
        (CHOICE | {"options": ["a", "a"]}, "different `options`"),
        (CHOICE | {"answer": []}, "needs `ask` and `answer`"),
        ({"id": "c", "kind": "card", "ask": "Why?", "answer": " "}, "needs `ask` and `answer`"),
        (CHOICE | {"kind": "number", "answer": ["many"]}, "needs a plain number"),
        (CHOICE | {"kind": "number", "answer": ["1/2"]}, "needs a plain number"),
        (CHOICE | {"answer": ["a", "a"]}, "the same `answer` twice"),
        ({"id": "n1", "kind": "note"}, "needs `text`"),
        (CHOICE | {"id": "a b"}, "items.0.id"),
        (CHOICE | {"kind": "essay"}, "items.0.kind"),
    ],
)
def test_a_block_that_cannot_be_used_says_what_is_wrong(item: dict, said: str) -> None:
    with pytest.raises(Invalid) as error:
        content_of(with_block([item]))
    assert said in error.value.message


def test_two_blocks_and_two_items_with_one_id() -> None:
    with pytest.raises(Invalid, match="more than one content block"):
        content_of(with_block([CHOICE]) * 2)
    with pytest.raises(Invalid, match="an id of its own"):
        content_of(with_block([CHOICE, CHOICE]))
    with pytest.raises(Invalid, match="not JSON"):
        content_of('<script id="content" type="application/json">{oops</script>')


@pytest.mark.parametrize(
    ("words", "number"),
    [
        *[("1,250.5", 1250.5), ("−3", -3), ("12 km", 12), ("$40", 40), ("many", None), ("", None)],
        *[("2,01", 2.01), ("1.250,5", 1250.5), ("1 250", 1250), (".5", 0.5), ("-0.5 m", -0.5)],
        *[("3e8", 3e8), ("6.02 × 10^23", 6.02e23), ("5 eggs", 5), ("1/2", None), ("3-5", None)],
    ],
)
def test_numbers_as_people_write_them(words: str, number: float | None) -> None:
    assert number_in(words) == number


def test_numbers_in_the_block_may_be_written_as_numbers() -> None:
    item = CHOICE | {"kind": "number", "answer": [2.01], "claims": [3]}
    content = content_of(with_block([item]))
    assert content is not None
    assert (content.items[0].answer, content.items[0].claims) == (["2.01"], ["3"])


def test_one_answer_may_stand_without_a_list() -> None:
    page = with_block(
        [CHOICE | {"answer": "a"}, CHOICE | {"id": "q2", "kind": "number", "answer": 2}]
    )
    content = content_of(page)
    assert content is not None
    assert [each.answer for each in content.items] == [["a"], ["2"]]
    note = content_of(with_block([{"id": "n", "kind": "note", "text": "Look.", "answer": ""}]))
    assert note is not None
    assert note.items[0].answer == []


def test_a_hostile_page_does_not_hold_up_the_service() -> None:
    began = time.monotonic()
    prepared(b"<!-- a -->" * 50_000 + b"<p>")
    prepared(b"<!--" * 50_000)
    for piece in ("<script>", "<script ", "<style></script>", "</script ", '<script id="content">'):
        page = piece * 30_000
        assert own_code(page) == page
        assert content_of(page) is None
    number_in("1 " * 50_000 + "x")
    assert time.monotonic() - began < 5


def test_only_an_unchanged_library_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    library = "var Chart = 1;"
    known = {hashlib.sha256(library.encode()).hexdigest(): "Chart.js 4"}
    monkeypatch.setattr("dobby.deliverables.content_block.BLOCKS", known)
    text = f"<script>{library}</script><script>{library} steal()</script>"
    assert own_code(text) == (
        f"<script>/* Chart.js 4, unchanged */</script><script>{library} steal()</script>"
    )


def test_a_picture_in_the_page_does_not_fill_what_reviewers_read() -> None:
    page = f'<img src="data:image/png;base64,{"iVBO/+" * 100}==" alt="A map"><script>go()</script>'
    assert own_code(page) == (
        '<img src="data:image/png;base64,(not shown)" alt="A map"><script>go()</script>'
    )


def test_what_a_page_worked_out_beforehand_does_not_fill_what_reviewers_read() -> None:
    rows = ",".join(f"[{n},{n * 2}]" for n in range(500))
    page = f'<script>const worked_out = {{"names":["a","b"],"rows":[{rows}]}}</script>'
    left = '"rows":["(499 rows, not shown)",[499,998]]'
    assert own_code(page) == f'<script>const worked_out = {{"names":["a","b"],{left}}}</script>'
    short = f"<script>const prices = [{','.join('[1,2]' for _ in range(100))}]</script>"
    assert own_code(short) == short


def test_the_shelf_and_the_list_here_are_the_same() -> None:
    shelf = json.loads(SHELF.read_text(encoding="utf-8"))
    assert {each["sha256"]: f"{each['name']} {each['version']}" for each in shelf}.keys() == (
        libraries.BLOCKS.keys()
    )


def test_the_script_of_the_preview_comes_after_the_doctype_and_before_all_else() -> None:
    ready = prepared(b"\xef\xbb\xbf<!-- x --><!DOCTYPE html><p>1").decode("utf-8-sig")
    assert ready == f"<!-- x --><!DOCTYPE html><script>{script()}</script><p>1"
    assert prepared(b"<p>1").endswith(b"</script><p>1")
    assert "</script" not in script()


def test_the_web_app_frames_a_page_as_the_check_does() -> None:
    if not SHEET.exists():
        pytest.skip("The web app is not here.")
    assert f'sandbox="{FRAME}"' in SHEET.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("page", "links"),
    [
        ("", []),
        ('<a href=" HTTPS://a.example/?b=1&amp;c=2 ">x</a>', ["HTTPS://a.example/?b=1&c=2"]),
        (
            '<a href="tel:+44 1"><area href="mailto:a@b.example">',
            ["tel:+44 1", "mailto:a@b.example"],
        ),
        ('<svg><a xlink:href="https://a.example"></a></svg>', ["https://a.example"]),
        (
            '<a href="https://a.example">1</a><a href="https://a.example">2</a>',
            ["https://a.example"],
        ),
        ('<a href="http://a.example"><a href="//a.example"><a href="more.html"><a href="#x">', []),
        ('<a href="javascript:alert(1)"><a href="data:text/html,x"><a href="file:///etc">', []),
        ('<!-- <a href="https://a.example"> --><img src="https://a.example">', []),
        ("<script>x = '<a href=\"https://a.example\">'</script>", []),
        (f'<a href="https://a.example/{"x" * 2_000}">', []),
        (f'<img src="data:,{"x" * 12_000_000}"><a href="tel:1">', ["tel:1"]),
    ],
)
def test_the_addresses_that_stand_in_a_page(page: str, links: list[str]) -> None:
    assert leads_to(page.encode()) == links
