"""The command that opens a finished page. Every fault here shows only at one size or one value."""

import subprocess
import sys
from pathlib import Path

import pytest
from dobby_check.pages import main
from dobby_page import page
from PIL import Image

RANGE = '<input type="range" name="n" min="1" max="5" step="1" value="2" aria-label="N">'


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
            "The page breaks off",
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
    page(
        path, f'{style}<main class="paper"><h1>One</h1></main><main class="paper"><p>Two</p></main>'
    )
    code, said = _look(path, capsys)
    assert code == 0 and f"one-print.pdf, 2 sheets of {size}" in said, said
    assert sorted(each.name for each in tmp_path.glob("one-print-*.png")) == [
        "one-print-1.png",
        "one-print-2.png",
    ]
