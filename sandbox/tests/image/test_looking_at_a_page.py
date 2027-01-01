"""The command that opens a finished page. Every fault here shows only at one size or one value."""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from dobby_check.pages import main
from dobby_page import page
from PIL import Image

RANGE = '<input type="range" name="n" min="1" max="5" step="1" value="2" aria-label="N">'
FIELD = '<label>Name <input type="text" name="who"></label>'


def _look(path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    capsys.readouterr()
    code = main(path)
    return code, capsys.readouterr().out


def test_a_sound_page_and_its_pictures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "one.html"
    big = '<p data-when="big" style="height:3000px">Big</p>'
    page(path, f"<main><h1>One</h1>{RANGE}{big}</main>", work=lambda n: {"big": n == 5})
    code, said = _look(path, capsys)
    assert (code, "MEND" in said) == (0, False), said
    sizes = {each.name: Image.open(each).size for each in tmp_path.glob("*.png")}
    assert sizes["one-1440.png"] == (1440, 900) and sizes["one-390.png"][0] == 390
    assert sizes["one-1440-changed.png"][1] > 3000 and sizes["one-390-changed.png"][1] > 3000


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        (
            '<h1><span data-when="most">All</span></h1>',
            "headline: nothing stands in it for these values (1440 wide, with n=1)",
        ),
        (
            '<h1>One</h1><p style="font-size:9px" data-when="most">Tiny</p>',
            "phone: words under 11 px",
        ),
        ("<h1>One</h1><script>nothing.at = 1</script>", "A script stops: nothing is not defined"),
        (
            '<h1>One</h1><script>dobby.on(({n}) => { if (n === 4) throw new Error("four") })'
            "</script>",
            "drawing: four (1440 wide, with n=4)",
        ),
        (
            "<h1>One</h1><script>dobby.on(({n}) => { if (n === 4) location.href = 'about:blank' })"
            "</script>",
            "A script leaves the page for about:blank",
        ),
        ('<h1>One</h1><a data-show=\'{"n": 5}\'>Five</a><p data-c="c9">1</p>', "c9"),
    ],
)
def test_faults_and_where_they_are(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, fault: str
) -> None:
    path = tmp_path / "one.html"
    page(path, f"<main>{RANGE}{body}</main>", work=lambda n: {"most": n > 1})
    code, said = _look(path, capsys)
    assert code == 1 and fault in said, said
    assert said.count("MEND") == 1, said


@pytest.mark.parametrize(
    "script",
    [
        "location.href = 'ADDRESS'",
        "setTimeout(() => { location.href = 'ADDRESS' }, 90_000)",
        "addEventListener('change', () => { location.href = 'ADDRESS' })",
    ],
)
@pytest.mark.parametrize("address", ["https://example.org/", "about:blank", "other.html"])
@pytest.mark.parametrize("make", [page, lambda path, html: path.write_text(html)])
def test_a_script_that_leaves_for_another_address(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    make: Callable[[Path, str], object],
    address: str,
    script: str,
) -> None:
    (tmp_path / "other.html").write_text("<h1>Two</h1>")
    script = script.replace("ADDRESS", address)
    make(tmp_path / "one.html", f"<main><h1>One</h1>{FIELD}</main><script>{script}</script>")
    code, said = _look(tmp_path / "one.html", capsys)
    assert (code, said.count("MEND")) == (1, 1), said
    assert "A script leaves the page for" in said and address in said, said


@pytest.mark.parametrize(
    "way",
    [
        "location.reload()",
        "location.search = 'again'",
        "location.href = 'https://example.org/'",
        "location.href = 'about:blank'",
        "window.open('https://example.org/')",
    ],
)
def test_a_press_may_open_another_address(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], way: str
) -> None:
    fields = TICKS + AMOUNT.format("")  # so many that the buttons are pressed
    button = f'<button onclick="{way}">Go</button>'
    page(tmp_path / "one.html", f"<main><h1>One</h1>{fields}{button}</main>")
    code, said = _look(tmp_path / "one.html", capsys)
    assert (code, "MEND" in said) == (0, False), said


@pytest.mark.parametrize(
    "way",
    [
        "location.reload()",
        "location.href = 'https://example.org/'",
        "window.open('https://example.org/')",
    ],
)
def test_a_press_on_an_item_may_open_another_address(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], way: str
) -> None:
    items = f'<li data-place="a" onclick="{way}">A</li><li data-place="b">B</li>'
    page(tmp_path / "one.html", f'<main><h1>One</h1><ol data-pick="place">{items}</ol></main>')
    code, said = _look(tmp_path / "one.html", capsys)
    assert (code, "MEND" in said) == (0, False), said


def test_a_page_that_opens_itself_by_its_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "plan (1).html"
    path.write_text(
        "<h1>One</h1><script>if (!location.search) location.href = 'plan (1).html?a'</script>"
    )
    assert _look(path, capsys)[0] == 0


def test_a_fault_at_one_step_of_many(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "one.html"
    many = RANGE.replace('max="5"', 'max="50"')
    headline = '<h1><span data-when="more">More</span><span data-when="less">Less</span></h1>'
    page(path, f"<main>{many}{headline}</main>", work=lambda n: {"more": n > 37, "less": n < 37})
    code, said = _look(path, capsys)
    assert code == 1 and "with n=37)" in said, said


def test_a_script_without_an_end(tmp_path: Path) -> None:
    path = tmp_path / "one.html"
    script = "<script>dobby.on(({n}) => { while (n === 4); })</script>"
    page(path, f"<main><h1>One</h1>{RANGE}{script}</main>", work=lambda n: {})
    code = "import sys; from dobby_check import pages; pages._PATIENCE_S = 8; "
    code += "from pathlib import Path; pages.main(Path(sys.argv[1]))"
    done = subprocess.run(
        [sys.executable, "-c", code, str(path)], capture_output=True, text=True, timeout=60
    )
    assert "MEND: The page does not answer within 8 seconds (1440 wide, with n=4)" in done.stdout
    assert (done.returncode, "one-1440.png" in done.stdout) == (1, True)


def test_a_page_without_the_shelf(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "one.html"
    path.write_text('<h1>One</h1><img src="away.png">')
    code, said = _look(path, capsys)
    assert code == 1 and "away.png does not load (1440 wide)" in said, said
    assert sorted(each.name for each in tmp_path.glob("*.png")) == ["one-1440.png", "one-390.png"]
    assert _look(tmp_path / "two.html", capsys) == (1, f"There is no {tmp_path / 'two.html'}.\n")


def test_results_that_are_out_of_sight_on_a_phone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "one.html"
    size = '<input type="number" name="size" min="1" max="3" step="1" aria-label="Size">'
    idle = '<input type="checkbox" name="idle" aria-label="Idle">'
    result = '<p data-when="ready"><output name="sum"></output></p>'
    far = '<div style="height:2000px"></div>'
    body = f"<main><h1>One</h1>{{}}{RANGE}{far}{size}{{}}{idle}</main>"

    def work(n: int, size: int | None, idle: bool) -> dict[str, object]:
        return {"ready": size is not None, "sum": n * (size or 0)}

    page(path, body.format(result, ""), work=work)
    code, said = _look(path, capsys)
    assert code == 0 and "out of sight while somebody sets size." in said, said
    page(path, body.format(result, result), work=work)
    assert "out of sight" not in _look(path, capsys)[1]


def test_a_headline_that_is_out_of_sight(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "one.html"
    near = '<p>So <output name="half" data-places="1"></output></p>'
    body = '<main><h1>Take <output name="sum"></output></h1><div style="height:2000px"></div>'
    for more, is_named in (("", True), ('<output name="sum"></output>', False)):
        page(
            path, f"{body}{RANGE}{near}{more}</main>", work=lambda n: {"sum": 2 * n, "half": n / 2}
        )
        assert ("out of sight while somebody sets n." in _look(path, capsys)[1]) == is_named


@pytest.mark.parametrize(
    ("style", "size"),
    [("", "210 by 297 mm"), ("<style>@page{size:letter}</style>", "216 by 279 mm")],
)
def test_a_sheet_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], style: str, size: str
) -> None:
    path = tmp_path / "one.html"
    (tmp_path / "one-print-3.png").touch()
    sheet = '<main class="dobby-paper">{}</main>'
    page(path, style + sheet.format("<h1>One</h1>") + sheet.format("<p>Two</p>"))
    code, said = _look(path, capsys)
    assert code == 0 and f"one-print.pdf, 2 sheets of {size}" in said, said
    assert sorted(each.name for each in tmp_path.glob("one-print-*.png")) == [
        "one-print-1.png",
        "one-print-2.png",
    ]


def _own(calc: str, more: str = "") -> str:
    return f"<script>function calc(now) {{ {calc} }}</script>{more}"


@pytest.mark.parametrize(
    ("field", "result", "is_named"),
    [
        ('type="text" inputmode="decimal" name="kg"', "Number(now.kg) * 3", True),
        ('type="number" name="kg"', "now.kg * 3", True),
        ('type="time" name="kg"', "now.kg.slice(0, 2) + ' h'", True),
        ('type="text" name="kg"', "now.kg", False),  # a name that is only repeated in a letter
        ('type="text" name="kg"', "3", False),
    ],
)
def test_results_of_a_field_that_is_typed_freely(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], field: str, result: str, is_named: bool
) -> None:
    path = tmp_path / "one.html"
    other = '<label>Who <input type="text" name="who"></label>'
    body = f"""<main><h1>One</h1><label>Kg <input {field}></label>{other}
<div style="height:2000px"></div><p data-when="known"><output name="sum"></output></p></main>"""
    script = _own(f"return {{known: Boolean(now.kg && now.who), sum: {result}}}")
    page(path, body + script)
    code, said = _look(path, capsys)
    assert code == 0, said
    assert ("out of sight while somebody sets kg." in said) is is_named, said
    assert ("out of sight" in said) is is_named, said


@pytest.mark.parametrize(
    ("shown", "fault"),
    [
        ('<output name="n"></output> pieces', "output n: no value (1440 wide, with n emptied)"),
        ('<span data-when="known"><output name="n"></output> pieces</span>', ""),
    ],
)
def test_a_number_field_that_is_emptied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], shown: str, fault: str
) -> None:
    path = tmp_path / "one.html"
    body = f"<main><h1>One</h1>{RANGE.replace('range', 'number')}<p>{shown}</p></main>"
    page(path, body, work=lambda n: {"known": n is not None})
    code, said = _look(path, capsys)
    assert (code, fault in said, said.count("MEND")) == (int(bool(fault)), True, code), said


CLOCK = """
const words = () => {
  const now = new Date(), minutes = now.getHours() * 60 + now.getMinutes();
  const at = document.querySelector('[type=time]')?.value ?? '12:00';
  return at ? `${Number(at.slice(0, 2)) * 60 + Number(at.slice(3)) - minutes} min to go` : '';
};
const draw = () => { document.querySelector('#left').textContent = words(); };
addEventListener('DOMContentLoaded', draw); addEventListener('input', draw);
"""


@pytest.mark.parametrize(
    ("body", "script", "stands_still"),
    [
        ("", CLOCK, "120 min to go"),
        ("", CLOCK + "setInterval(draw, 1000);", ""),
        ('<label>Curtain <input type="time" name="at"></label>', CLOCK, "119 min to go"),
        # What does not hang on the clock, and what notes the moment of a tick.
        ("<p>Read at 10:01</p><p>Take 5</p>", "", ""),
        ("", "left.textContent = `Card ${Math.floor(Math.random() * 1e6)}`", ""),
        (
            '<label><input type="checkbox" name="in"> In</label>',
            "document.querySelector('[name=in]').oninput = () => "
            "{ left.textContent = `In at ${new Date().toTimeString()}`; }",
            "",
        ),
        (
            '<label>Kg <input name="kg"></label>',
            "document.querySelector('[name=kg]').oninput = () => "
            "{ left.textContent = `Weighed at ${new Date().toTimeString()}`; }",
            "",
        ),
        ("", "left.textContent = `No. ${crypto.randomUUID()}`", ""),
        ("", "left.textContent = `No. ${crypto.getRandomValues(new Uint8Array(9))}`", ""),
        ("", "left.textContent = (30 - new Date().getMinutes()).toLocaleString('ar-EG')", "٣٠"),
    ],
)
def test_a_page_that_is_left_open(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    body: str,
    script: str,
    stands_still: str,
) -> None:
    path = tmp_path / "one.html"
    page(path, f'<main><h1>One</h1>{body}<p id="left"></p></main><script>{script}</script>')
    code, said = _look(path, capsys)
    assert (code, said.count("MEND")) == ((1, 1) if stands_still else (0, 0)), said
    assert not stands_still or f"MEND: “{stands_still}” stands still." in said, said


def test_a_page_with_more_buttons_than_there_is_time_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dobby_check.emptying._SECONDS", 0)
    page(tmp_path / "one.html", f"<main><h1>One</h1>{TICKS}{AMOUNT.format('')}</main>")
    code, said = _look(tmp_path / "one.html", capsys)
    assert code == 0 and "no press empties" not in said, said


NULLS = """data-show='{"a": null, "b": null, "c": null, "d": null}'"""
TICKS = "".join(f'<label><input type="checkbox" name="{name}"> {name}</label>' for name in "abc")
AMOUNT = '<label>D <input type="number" name="d"{}></label>'
SETTINGS = "".join(
    f'<label>{name} <select name="{name}"><option>1<option>2</select></label>' for name in "efgh"
)


@pytest.mark.parametrize(
    ("body", "is_named"),
    [
        (TICKS + AMOUNT.format(""), True),
        (TICKS, False),
        (SETTINGS + RANGE, False),
        (TICKS + AMOUNT.format("") + f"<button {NULLS}>Next</button>", False),
        # What comes back is the case before, and one of four is not enough.
        (AMOUNT.format(' value="7"') + TICKS.replace('"> ', '" checked> ')
         + f"<button {NULLS}>Next</button>", True),
        (TICKS + AMOUNT.format("") + """<button data-show='{"a": null}'>Not a</button>""", True),
        # One that asks again, by itself or by the browser.
        (TICKS + AMOUNT.format("") + """<button onclick="this.dataset.sure ? dobby.set({a: null,
         b: null, c: null, d: null}) : this.dataset.sure = 1">New</button>""", False),
        (TICKS + AMOUNT.format("") + """<button onclick="if (confirm('Sure?')) dobby.set({a: null,
         b: null, c: null, d: null})">New</button>""", False),
        (f"<form>{TICKS}{AMOUNT.format('')}<button type='reset'>New</button></form>", False),
        # By opening the page anew, in a window of its own, with a link, or the last of many.
        (TICKS + AMOUNT.format("") + "<button onclick='history.replaceState(null, ``, "
         "location.pathname); location.reload()'>New</button>", False),
        (TICKS + AMOUNT.format("") + "<button onclick='location.reload()'>New</button>", True),
        (TICKS + AMOUNT.format("") + "<button onclick='sure.showModal()'>New</button>"
         f"<dialog id='sure'><p>Sure?</p><button {NULLS}>Yes</button></dialog>", False),
        (TICKS + AMOUNT.format("") + f"<a href='#' {NULLS}>New</a>", False),
        (TICKS + AMOUNT.format("") + "<button>1</button>" * 70 + f"<button {NULLS}>New</button>",
         False),
    ],
)  # fmt: skip
def test_a_press_that_empties_the_page(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, is_named: bool
) -> None:
    path = tmp_path / "one.html"
    page(path, f"<main><h1>One</h1>{body}</main>")
    code, said = _look(path, capsys)
    assert (code, "no press empties what is filled in: " in said) == (0, is_named), said


def test_a_class_that_the_shelf_gives_to_its_own_parts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "one.html"
    style = "<style>{}{{color:var(--text)}}</style><main><h1>One</h1></main>"
    page(path, style.format("@media print{p .dobby-slip") + "<style>}</style>")
    code, said = _look(path, capsys)
    assert code == 0 and "styles for the class dobby-slip, which" in said, said
    page(path, style.format(".slip, main.dobby-paper, [href='.dobby-slip']"))
    assert "styles for the class" not in _look(path, capsys)[1]


def test_a_language_that_the_shelf_does_not_know(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "one.html"
    body = f'<main><h1>Yksi</h1><output name="n" data-step="1"></output>{RANGE}</main>'
    page(path, body, lang="fi")
    code, said = _look(path, capsys)
    assert code == 0, said
    assert """does not know fi. These words""" in said, said
    assert """records={"shelf-words": {"Less": "…", "More": "…"}}""" in said, said
    page(path, body, lang="fi", records={"shelf-words": {"Less": "Vähemmän", "More": "Enemmän"}})
    assert "shelf-words" not in _look(path, capsys)[1]
    page(path, body.replace("Yksi", "Uno"), lang="it")
    assert "shelf-words" not in _look(path, capsys)[1]
