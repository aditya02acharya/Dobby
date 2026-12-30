"""The one token counter: dense text counts for more, and nothing is cut longer than asked."""

import json

import pytest

from dobby.core.tokens import json_tokens, message_tokens, shorten, text_tokens
from dobby.gateway.tokens import request_tokens

PROSE = "The city council agreed on Tuesday to order forty more electric buses. " * 40
TABLE = "\n".join(
    f"| {row} | {row * 37 % 1000} | {row * 91 % 100}.{row % 10} |" for row in range(300)
)
RECORDS = json.dumps([{"id": n, "ok": True, "v": [n, n + 1]} for n in range(200)])


def test_prose_is_counted_at_about_four_characters_a_token() -> None:
    assert 3.6 <= len(PROSE) / text_tokens(PROSE) <= 4.6


@pytest.mark.parametrize("dense", [TABLE, RECORDS])
def test_tables_and_records_take_about_twice_the_tokens_of_prose(dense: str) -> None:
    """The guess by length alone was 1.3 to 2.25 times too low here, and windows overflowed."""
    assert len(dense) / text_tokens(dense) < 2.4


def test_other_scripts_count_by_the_character() -> None:
    assert text_tokens("東京都交通局") >= 6
    assert text_tokens("") == 0


def test_the_engine_and_the_gateway_count_alike() -> None:
    message = {"role": "user", "content": TABLE}
    sent = request_tokens({"messages": [message]})
    assert 0.9 <= message_tokens(message) / sent <= 1.0  # the gateway also counts JSON's marks
    assert json_tokens({"a": TABLE}) >= text_tokens(TABLE)


@pytest.mark.parametrize("text", [PROSE, TABLE, RECORDS, "東京都" * 500, PROSE + TABLE])
def test_what_is_shortened_fits_and_wastes_little(text: str) -> None:
    cut = shorten(text, 200, " [more]")
    assert cut.endswith(" [more]")
    assert text.startswith(cut.removesuffix(" [more]"))
    assert 150 <= text_tokens(cut) <= 200
    assert shorten("short", 200, " [more]") == "short"
