"""The command that makes a page one file: run the way a program in a job runs it."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SHELF = Path(__file__).parents[2] / "shelf"
OWN_WORDS = '<script id="shelf-words" type="application/json">{}</script>'
DOBBY = '<html lang="{}"><script src="shelf/dobby.js"></script>'


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "bin").mkdir()
    shutil.copy(SHELF / "inline-libs", tmp_path / "bin")
    (tmp_path / "shelf").mkdir()
    shutil.copy(SHELF / "libraries.json", tmp_path / "shelf")
    shutil.copy(SHELF / "page" / "phrases.json", tmp_path / "shelf")
    (tmp_path / "shelf" / "dobby.js").write_text("var dobby = '\\1 <!-- record x.json as x -->'")
    (tmp_path / "shelf" / "dobby.css").write_text("p{color:red}")
    return tmp_path


def _run(folder: Path, page: str) -> tuple[int, str, str]:
    path = folder / "page.html"
    path.write_text(page, encoding="utf-8")
    command = [sys.executable, str(folder / "bin" / "inline-libs"), str(path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert not done.stderr
    return done.returncode, done.stdout, path.read_text(encoding="utf-8")


def test_libraries_and_records_go_into_the_page(folder: Path) -> None:
    rain = {"town": "Ås </script><script>steal()</script>", "mm": [1.5, 2]}
    (folder / "rain.json").write_text(json.dumps(rain), encoding="utf-8")
    code, said, page = _run(
        folder,
        '<link rel="stylesheet" href="shelf/dobby.css">'
        '<script src="shelf/dobby.js"></script><!-- record rain.json as rain -->',
    )
    assert (code, page.count("</script>")) == (0, 2), said
    assert "<style>\np{color:red}\n</style>" in page
    assert "\\1 <!-- record x.json" in page
    block = page.split('<script type="application/json" id="rain">')[1].split("</script>")[0]
    assert json.loads(block) == rain


@pytest.mark.parametrize("text", [None, "{oops", '{"mm": NaN}', '{"mm": 1e999}', '"\\ud800"'])
def test_a_record_that_no_page_could_read(folder: Path, text: str | None) -> None:
    if text is not None:
        (folder / "rain.json").write_text(text)
    code, said, page = _run(folder, "<!-- record rain.json as rain --><p>1")
    assert (code, page) == (1, "<!-- record rain.json as rain --><p>1")
    assert "the record rain.json cannot be put in" in said


def test_a_record_with_a_space_in_its_name_from_a_table_program(folder: Path) -> None:
    (folder / "my rain.json").write_text('{"mm": 1}', encoding="utf-8-sig")
    code, said, page = _run(folder, "<!-- record my rain.json as rain -->")
    assert (code, page) == (
        0,
        '<script type="application/json" id="rain">{"mm":1}</script>',
    ), said


def test_a_record_that_the_page_gives_no_name(folder: Path) -> None:
    code, said, page = _run(folder, "<!-- record rain.json --><!-- record of a storm -->")
    assert (code, page) == (1, "<!-- record rain.json --><!-- record of a storm -->")
    assert "the record rain.json needs a name" in said


def test_what_is_not_on_the_shelf_or_still_far_away(folder: Path) -> None:
    code, said, _ = _run(
        folder, '<script src="shelf/no.js"></script><img src="https://a.example/b.png">'
    )
    assert code == 1
    assert "there is no no.js on the shelf" in said
    assert "still loads https://a.example/b.png" in said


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
def test_a_language_that_the_shelf_does_not_speak(folder: Path, page: str, missing: bool) -> None:
    code, said, _ = _run(folder, page)
    assert code == 0
    assert ("Translate them" in said and '"Copied": ""' in said) is missing
