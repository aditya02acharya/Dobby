"""The command that makes a page one file: run the way a program in a job runs it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

OWN_WORDS = '<script id="shelf-words" type="application/json">{}</script>'
DOBBY = '<html lang="{}"><script src="shelf/dobby.js"></script>'


def _run(shelf: Path, page: str) -> tuple[int, str, str]:
    path = shelf / "page.html"
    path.write_text(page, encoding="utf-8")
    command = [sys.executable, str(shelf / "bin" / "inline-libs"), str(path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert not done.stderr
    return done.returncode, done.stdout, path.read_text(encoding="utf-8")


def test_libraries_and_records_go_into_the_page(shelf: Path) -> None:
    rain = {"town": "Ås </script><script>steal()</script>", "mm": [1.5, 2]}
    (shelf / "rain.json").write_text(json.dumps(rain), encoding="utf-8")
    code, said, page = _run(
        shelf,
        '<link rel="stylesheet" href="shelf/dobby.css">'
        '<script src="shelf/dobby.js"></script><!-- record rain.json as rain -->',
    )
    assert (code, page.count("</script>")) == (0, 2), said
    assert "<style>\np{color:red}\n</style>" in page
    assert "\\1 <!-- record x.json" in page
    block = page.split('<script type="application/json" id="rain">')[1].split("</script>")[0]
    assert json.loads(block) == rain


@pytest.mark.parametrize("text", [None, "{oops", '{"mm": NaN}', '{"mm": 1e999}', '"\\ud800"'])
def test_a_record_that_no_page_could_read(shelf: Path, text: str | None) -> None:
    if text is not None:
        (shelf / "rain.json").write_text(text)
    code, said, page = _run(shelf, "<!-- record rain.json as rain --><p>1")
    assert (code, page) == (1, "<!-- record rain.json as rain --><p>1")
    assert "the record rain.json cannot be put in" in said


def test_a_record_with_a_space_in_its_name_from_a_table_program(shelf: Path) -> None:
    (shelf / "my rain.json").write_text('{"mm": 1}', encoding="utf-8-sig")
    code, said, page = _run(shelf, "<!-- record my rain.json as rain -->")
    assert (code, page) == (
        0,
        '<script type="application/json" id="rain">{"mm":1}</script>',
    ), said


def test_a_record_that_the_page_gives_no_name(shelf: Path) -> None:
    code, said, page = _run(shelf, "<!-- record rain.json --><!-- record of a storm -->")
    assert (code, page) == (1, "<!-- record rain.json --><!-- record of a storm -->")
    assert "the record rain.json needs a name" in said


def test_what_is_not_on_the_shelf_or_still_far_away(shelf: Path) -> None:
    code, said, _ = _run(
        shelf, '<script src="shelf/no.js"></script><img src="https://a.example/b.png">'
    )
    assert code == 1
    assert "there is no no.js on the shelf" in said
    assert "still loads https://a.example/b.png" in said


FAR = "https://a.example/b"


@pytest.mark.parametrize(
    "part",
    [
        "<style>p{background:url(%s)}</style>",
        "<STYLE>@font-face{src:local(x), URL( '%s' )}</STYLE>",
        "<style>@import url(%s);</style>",
        '<style>@import "%s" print;</style>',
        "<style>/* one */ p{background:url(data:image/png;base64,AA),url(%s)}</style>",
        '<p style="background:url(&quot;%s&quot;)">1',
        '<svg><rect fill="url(%s)"/></svg>',
        '<img srcset="%s 2x">',
        '<img src="data:," srcset="data:image/png;base64,AA 1x, %s 2x">',
        '<source srcset="data:image/png;base64,AA 400w,%s">',
        '<link rel="preload" as="image" imagesrcset="%s">',
        '<svg><image xlink:href="%s"/></svg>',
        '<video poster="%s"></video>',
        '<video><track src="%s"></video>',
        '<object data="%s"></object>',
        '<input type="image" src="%s">',
        '<svg><feImage href="%s"/></svg>',
        '<img alt="a > b" src="%s">',
    ],
)
def test_every_way_to_load_something(shelf: Path, part: str) -> None:
    code, said, _ = _run(shelf, part % FAR)
    assert (code, said.count("still loads"), f"still loads {FAR}. " in said) == (1, 1, True), said


@pytest.mark.parametrize(
    "part",
    [
        "<style>/* url(%s) */ p{fill:url(#a)}</style>",
        "<style>@namespace svg url(%s);</style>",
        "<style>p{background:url(\"data:image/svg+xml,<svg fill='url(%s)'/>\")}</style>",
        "<p>Write url(%s) or srcset=x",
        '<a href="%s">1</a>',
        "<script>const style = '<style>p{background:url(%s)}</style>'</script>",
        "<!-- <img src='%s'> -->",
        '<svg><rect fill="url(#a)" style="mask:url(#b)"/></svg><img srcset="data:,a 2x">',
    ],
)
def test_what_only_looks_like_loading(shelf: Path, part: str) -> None:
    code, said, _ = _run(shelf, part % FAR if "%s" in part else part)
    assert code == 0, said


@pytest.mark.parametrize(
    ("page", "missing"),
    [
        (DOBBY.format("fi-FI"), True),
        (DOBBY.format("de-AT"), False),
        (DOBBY.format("en"), False),
        (DOBBY.format("fi") + OWN_WORDS, False),
        ('<html lang="fi"><p>1', False),
    ],
)
def test_a_language_that_the_shelf_does_not_speak(shelf: Path, page: str, missing: bool) -> None:
    code, said, _ = _run(shelf, page)
    assert code == 0
    assert ("Translate them" in said and '"Copied": ""' in said) is missing
