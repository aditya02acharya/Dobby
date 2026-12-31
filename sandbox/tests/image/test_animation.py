from math import pi, sin
from pathlib import Path

import pytest
from dobby_draw import Picture, animate
from PIL import Image, ImageSequence


@pytest.mark.parametrize(("turns", "jumps"), [(1, False), (0.25, True)])
def test_a_small_thing_that_jumps_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], turns: float, jumps: bool
) -> None:
    def draw(t: float) -> Picture:
        picture = Picture((400, 400))
        picture.add(f'<circle cx="{200 + 60 * sin(2 * pi * turns * t)}" cy="200" r="9"/>')
        return picture

    animate(draw, 1, tmp_path / "one.gif", fps=8)
    assert ("MEND" in capsys.readouterr().out) is jumps
    assert len(list(ImageSequence.Iterator(Image.open(tmp_path / "one.gif")))) == 8
    assert Image.open(tmp_path / "one-moments.png").size == (1632, 816)


@pytest.mark.parametrize("seconds", [0, 60])
def test_a_film_that_would_fill_the_memory_is_refused(tmp_path: Path, seconds: float) -> None:
    with pytest.raises(ValueError, match="has 1 to 144 pictures"):
        animate(lambda _: Picture("phone"), seconds, tmp_path / "one.webp")
