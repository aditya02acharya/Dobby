from collections.abc import Callable
from pathlib import Path

import pytest
from dobby_draw import Box, Picture
from dobby_draw.inspection import contrast

RING = (
    '<circle cx="540" cy="540" r="440" fill="none" stroke="#102030" stroke-width="160"/>'
    '<path id="arc" d="M120 540A420 420 0 0 1 960 540" fill="none"/>'
    '<text font-family="Inter" font-size="90" fill="{fill}" text-anchor="middle">'
    '<textPath href="#arc" startOffset="50%">Round the edge</textPath></text>'
)


def words(picture: Picture, text: str, box: Box, fill: str = "#102030") -> None:
    picture.text(text, box, "Inter", fill)


@pytest.mark.parametrize(
    ("fault", "spoil"),
    [
        ("edge of the sheet", lambda p: words(p, "Too far", Box(700, 400, 600, 100))),
        ("overlap", lambda p: words(p, "Another", Box(100, 130, 600, 100))),
        ("drawn later", lambda p: p.add('<rect width="300" height="230" fill="#f6b042"/>')),
        ("hard to read", lambda p: words(p, "Pale", Box(100, 400, 600, 100), "#eeeeee")),
        ("at least 26", lambda p: words(p, "Small print", Box(100, 400, 60, 20))),
        (
            "'Nowhere Sans' is not there",
            lambda p: p.add('<text y="500" font-size="60" font-family="Nowhere Sans">Hm</text>'),
        ),
        (
            "'Pacifico' has no \u65e5\u672c, so another is shown",
            lambda p: p.text("\u65e5\u672c", Box(300, 400, 300, 100), "Pacifico", "#102030"),
        ),
        (
            "'First the rest' runs over the edge",
            lambda p: p.add(
                '<text x="-60" y="500" font-size="60" font-family="Inter">First '
                '<tspan fill="#102030">the rest</tspan></text>'
            ),
        ),
    ],
)
def test_faults_are_named(tmp_path: Path, fault: str, spoil: Callable[[Picture], None]) -> None:
    picture = Picture()
    words(picture, "Good morning", Box(100, 100, 600, 100))
    spoil(picture)
    found = picture.save(tmp_path / "one.png")
    assert len(found) == 1
    assert fault in found[0]


def test_many_small_words_are_one_fault(tmp_path: Path) -> None:
    picture = Picture()
    for number in range(5):
        words(picture, str(number), Box(100 + 60 * number, 100, 40, 12))
    assert len(picture.save(tmp_path / "one.png")) == 1


@pytest.mark.parametrize(("fill", "count"), [("#ffffff", 0), ("#203040", 1)])
def test_words_on_a_curve_are_judged_where_they_stand(
    tmp_path: Path, fill: str, count: int
) -> None:
    picture = Picture()
    picture.add(RING.format(fill=fill))
    assert len(picture.save(tmp_path / "one.png")) == count


def test_contrast_of_black_and_white() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
