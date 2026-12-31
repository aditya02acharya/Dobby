import re
from pathlib import Path

import pytest
from dobby_draw import Box, Picture
from PIL import Image
from pypdf import PdfReader

WORDS = Box(100, 100, 800, 200)


def test_a_sound_picture_has_no_faults_and_is_written_in_each_form(tmp_path: Path) -> None:
    picture = Picture("a4")
    picture.text("Good morning", WORDS, "Inter:bold", "#102030")
    picture.add('<text x="100" y="500" font-size="60" font-family="Lato">By hand</text>')
    files = [tmp_path / f"one.{ending}" for ending in ("png", "jpg", "webp", "svg", "pdf")]
    assert picture.save(*files) == []
    assert Image.open(files[0]).size == (2480, 3507)
    assert files[3].read_text().count("@font-face") == 2
    assert files[4].read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize(("ground", "seen"), [("#ff0000", (255, 0, 0)), (None, (0, 0, 0, 0))])
def test_a_picture_without_ground_is_cut_out(
    tmp_path: Path, ground: str | None, seen: tuple[int, ...]
) -> None:
    Picture((40, 40), ground).save(tmp_path / "one.png")
    assert Image.open(tmp_path / "one.png").getpixel((5, 5)) == seen


def test_a_photo_fills_its_box(tmp_path: Path) -> None:
    picture = Picture((100, 100))
    picture.image(Image.new("RGB", (300, 80), "#0000ff"), Box(0, 0, 50, 100))
    picture.save(tmp_path / "one.png")
    drawn = Image.open(tmp_path / "one.png").convert("RGB")
    left, right = drawn.getpixel((25, 95)), drawn.getpixel((75, 95))
    assert isinstance(left, tuple) and left[2] > 240 and left[0] < 15
    assert right == (255, 255, 255)


def test_what_a_logo_leaves_free_stays_free(tmp_path: Path) -> None:
    logo = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    logo.paste((255, 0, 0, 255), (10, 10, 30, 30))
    picture = Picture((100, 100), "#00ff00")
    picture.image(logo)
    picture.save(tmp_path / "one.png")
    drawn = Image.open(tmp_path / "one.png")
    assert [drawn.getpixel(at) for at in ((5, 5), (50, 50))] == [(0, 255, 0), (255, 0, 0)]


def test_an_svg_brings_every_font_that_it_shows(tmp_path: Path) -> None:
    picture = Picture()
    picture.add(
        '<g font-family="Lato" font-weight="700"><text y="100" font-size="60">One</text></g>'
        '<text y="300" font-size="60" style="font-family:Anton">Two'
        '<tspan font-family="Noto Sans CJK SC">\u4e09</tspan></text>'
    )
    picture.save(tmp_path / "one.SVG")
    rules = re.findall(r"font-family:'(.*?)';font-weight:(\d+)", (tmp_path / "one.SVG").read_text())
    assert sorted(rules) == [("Anton", "400"), ("Lato", "700"), ("Noto Sans CJK SC", "400")]


@pytest.mark.parametrize(
    ("svg", "named"),
    [
        ('<image href="photo.jpg" width="9" height="9"/>', "photo.jpg is not inside"),
        ('<circle r="4">', "circle"),
        ("<g>M10 10L20 20Z</g>", "M10 10L20 20Z"),
        ("M5 5", "M5 5"),
        ('<path d="M1 1Lnan 2"/>', "drawn only up to"),
    ],
)
def test_what_would_not_be_drawn_is_refused(svg: str, named: str) -> None:
    picture = Picture()
    picture.add(svg)
    with pytest.raises(ValueError, match=named):
        _ = picture.svg


@pytest.mark.parametrize(
    ("size", "dots", "paper"),
    [
        ("a2-wide", (5006, 3540), (594, 420)),
        ("letter", (2550, 3300), (216, 279)),
        ((1080, 1080), (1080, 1080), (297, 297)),
    ],
)
def test_each_size_is_printed_as_large_as_it_is(
    tmp_path: Path, size: str | tuple[int, int], dots: tuple[int, int], paper: tuple[int, int]
) -> None:
    picture = Picture(size)
    picture.save(tmp_path / "one.png", tmp_path / "one.pdf")
    made = Image.open(tmp_path / "one.png").size
    assert made == pytest.approx(dots, abs=2)
    (sheet,) = PdfReader(tmp_path / "one.pdf").pages
    assert [float(side) / 72 * 25.4 for side in sheet.mediabox[2:]] == pytest.approx(paper, abs=1)


def test_small_print_on_a_poster_is_no_fault(tmp_path: Path) -> None:
    picture = Picture("a3")
    picture.text("Small print", Box(100, 400, 60, 20), "Inter", "#102030")
    assert picture.save(tmp_path / "one.png") == []


def test_a_weight_that_is_a_family_of_its_own(tmp_path: Path) -> None:
    picture = Picture()
    with pytest.raises(ValueError, match="others are families, as 'Lato Black'"):
        picture.text("Heavy", WORDS, "Lato:black", "#102030")
    picture.text("Heavy", WORDS, "Lato Black", "#102030")
    assert picture.save(tmp_path / "one.png") == []
