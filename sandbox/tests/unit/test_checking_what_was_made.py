"""What a program leaves out without a word is found when it is read back."""

import re
from pathlib import Path

import numpy as np
import pytest
import trimesh
import zxingcpp
from dobby_check.codes import check_code
from dobby_check.drawings import check_drawing
from dobby_check.scores import check_score
from dobby_check.solids import check_solid
from PIL import Image

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">{}</svg>'
WALTZ = "X:1\nT:Waltz\nM:3/4\nL:1/8\nK:G\n"
SCORE = """<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Two hands
</part-name></score-part></part-list><part id="P1"><measure number="7"><attributes><divisions>1
</divisions><time><beats>2</beats><beat-type>4</beat-type></time><staves>2</staves></attributes>
{}<backup><duration>2</duration></backup>{}</measure></part></score-partwise>"""
NOTE = (
    "<note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><voice>{0}</voice>"
    "<type>quarter</type><staff>{0}</staff></note>"
)


def _drawn(folder: Path, inside: str) -> Path:
    path = folder / "map.svg"
    path.write_text(SVG.format(inside), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "inside",
    [
        '<path d="M1 2L3 4ZM5,6 7,8z"/>',
        '<path d=" m.5.5-1-1h2v-3 q1 1 2 2 T 4 4 c0 0 1 1 2 2s1 1 2 2 "/>',
        '<path d="M0 0a1 1 0 0110 10A1 1 0 1 0 1e1 -2"/>',
        '<path d=""/><path/><g transform="none"><text id="None">nan</text></g>',
        f'<path d="M0 0{"L1 1" * 40000}"/>',
    ],
)
def test_a_whole_drawing(tmp_path: Path, inside: str) -> None:
    check_drawing(_drawn(tmp_path, inside))


@pytest.mark.parametrize(
    ("inside", "named"),
    [
        ('<path d="M1 2L3 4ZMZM5 6L7 8Z"/>', "“MZM5 6L7 8Z”"),
        ('<path d="M1 2Lnan 4"/>', "“Lnan 4”"),
        ('<path d="M1 2L3"/>', "“L3”"),
        ('<path d="L1 2"/>', "“L1 2”"),
        ('<path d="M1 2L3,,4"/>', "“L3,,4”"),
        ('<path d="M1 2 3 4 5"/>', "“M1 2 3 4 5”"),
        ('<circle cx="nan" cy="1" r="1"/>', 'cx="nan" of a <circle>'),
        ('<g transform="translate(None 0)"/>', "transform="),
        ("<path>", "No browser opens"),
    ],
)
def test_a_drawing_that_loses_shapes(tmp_path: Path, inside: str, named: str) -> None:
    with pytest.raises(ValueError, match=re.escape(named)):
        check_drawing(_drawn(tmp_path, inside))


@pytest.mark.parametrize(
    "bars",
    [
        "[G2B2] A2 F2|G6|",
        "D2|G2 B2 d2|G4|]",  # an upbeat, and the last bar without it
        "D2|:G2B2d2|G4:|D2|G2 B2 d2|G4|]",
        "D2|G6|G6|]",
        "(3GAB d2 e2|{a}G>A B2 d2-|d6|z6|",
        "G6|[M:4/4]G8|[M:C|]G8|",
        "[V:1]G6|\n[V:1]A6|]",
    ],
)
def test_bars_that_add_up(bars: str) -> None:
    check_score(WALTZ + bars)


@pytest.mark.parametrize(
    ("bars", "named"),
    [
        ("G6|[GB]2 A2 F2|G6|", "Bar 2 lasts 5/8 of a whole note, and its time is 3/4"),
        ("[GB]2 A2 F2|G6|", "Bar 1 lasts 5/8"),
        ("G6|G4|G6|", "Bar 2 lasts 1/2"),
        ("G6|[M:2/4]G6|", "Bar 2 lasts 3/4 of a whole note, and its time is 1/2"),
        ("V:1\nG6|\nV:2\nD6|", "one after the other"),
        ("[V:1]G6|[V:2]D6|", "one after the other"),
        ("(3G2A2B2 G2|G6|", "a triplet of quarters, which needs MusicXML"),
        ("", "no bars"),
    ],
)
def test_bars_that_do_not(bars: str, named: str) -> None:
    with pytest.raises(ValueError, match=named):
        check_score(WALTZ + bars)


def test_a_score_in_free_time() -> None:
    check_score(WALTZ.replace("3/4", "none") + "G6|G2|")


def test_voices_below_a_comment() -> None:
    with pytest.raises(ValueError, match="one after the other"):
        check_score("%abc-2.1\n" + WALTZ + "V:1\nG6|\nV:2\nD6|")


def test_one_of_two_voices_is_short() -> None:
    check_score(SCORE.format(NOTE.format(1) * 2, NOTE.format(2) * 2))
    with pytest.raises(ValueError, match="Bar 7 lasts 1/4"):
        check_score(SCORE.format(NOTE.format(1) * 2, NOTE.format(2)))


@pytest.mark.parametrize("form", ["stl", "3mf", "glb"])
def test_a_solid(tmp_path: Path, form: str) -> None:
    box = trimesh.creation.box([10, 20, 30])
    path = tmp_path / f"box.{form}"
    box.export(path)
    check_solid(path)
    trimesh.Trimesh(box.vertices, box.faces[1:]).export(path)
    with pytest.raises(ValueError, match="is not closed"):
        check_solid(path)
    trimesh.Trimesh(box.vertices, box.faces[:, ::-1], process=False).export(path)
    with pytest.raises(ValueError, match="look inwards"):
        check_solid(path)


def test_a_code_on_a_poster(tmp_path: Path) -> None:
    code = zxingcpp.create_barcode("https://a.example/", zxingcpp.BarcodeFormat.QRCode)
    poster = Image.new("RGB", (600, 800), "white")
    poster.paste(Image.fromarray(np.array(code.to_image(scale=8))), (150, 300))
    path = tmp_path / "poster.png"
    poster.save(path)
    check_code(path, "https://a.example/")
    with pytest.raises(ValueError, match=r"reads as https://a\.example/, and not as https://b"):
        check_code(path, "https://b.example/")
    poster.paste("red", (200, 330, 330, 460))
    poster.save(path)
    with pytest.raises(ValueError, match="cannot be read"):
        check_code(path, "https://a.example/")
