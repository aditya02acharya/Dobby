import re

import pytest
from dobby_draw import Box
from dobby_draw.lettering import Lettering, lettering

BOX = Box(100, 100, 600, 300)


def set_words(words: str, box: Box = BOX) -> Lettering:
    return lettering(words, box, font="Inter", fill="#000000")


def lines(one: Lettering) -> list[str]:
    return re.findall(r"<tspan[^>]*>([^<]*)", one.svg)


@pytest.mark.parametrize(
    "words", ["Hi", "Two words", "A longer sentence that has to be broken\nhere"]
)
@pytest.mark.parametrize("edge", [None, "#ffffff"])
def test_words_stay_in_their_box_and_fill_it_one_way(words: str, edge: str | None) -> None:
    one = lettering(words, BOX, font="Inter", fill="#000000", edge=edge).box
    assert one.x >= BOX.x - 1 and one.right <= BOX.right + 1
    assert one.y >= BOX.y - 1 and one.bottom <= BOX.bottom + 1
    assert one.width > BOX.width * 0.9 or one.height > BOX.height * 0.85


def test_no_word_is_left_alone_in_the_last_line() -> None:
    *others, last = lines(set_words("one two three four five six seven", Box(0, 0, 400, 150)))
    assert others
    assert len(last) > max(map(len, others)) / 2


def test_given_line_breaks_stay() -> None:
    assert lines(set_words("one\ntwo three")) == ["one", "two three"]


def test_words_are_escaped() -> None:
    assert lines(set_words("salt & <pepper>", Box(0, 0, 900, 40))) == ["salt &amp; &lt;pepper&gt;"]


def test_a_font_that_is_not_there_is_refused() -> None:
    with pytest.raises(ValueError, match="Papyrus"):
        lettering("a", BOX, font="Papyrus", fill="#000000")
