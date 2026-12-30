import pytest

from dobby.core.characters import show_hidden


@pytest.mark.parametrize(
    "text",
    [
        "Plain\ttext,\nwith lines.",
        "Größe: 5 µm, ça va, 東京, Привет",
        "می\u200cخواهم",  # noqa: RUF001 - Persian, where a joiner keeps two parts of a word apart
        "क्\u200dष",
        "\u2764\ufe0f\u200d\U0001f525 \U0001f469\U0001f3fd\u200d\U0001f4bb 1\ufe0f\u20e3",
        "\u00a9\ufe0f",
    ],
)
def test_ordinary_writing_is_left_alone(text):
    assert show_hidden(text) == text


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("pay\u202efdp.exe", "pay[U+202E]fdp.exe"),
        ("a\u200bb", "a[U+200B]b"),
        ("Hi\U000e0041", "Hi[U+E0041]"),
        # Sixteen forms of one character, or 240, are half a byte or a byte each.
        ("\U0001f600\ufe01\U000e0123", "\U0001f600[U+FE01][U+E0123]"),
        ("ok\ufe0f", "ok[U+FE0F]"),
        ("می\u200c\u200d\u200c", "می\u200c[U+200D][U+200C]"),
        ("Yes\u200c\u200d", "Yes[U+200C][U+200D]"),
        ("\u200d", "[U+200D]"),
        ("a\u3164b\u2800c\u034f", "a[U+3164]b[U+2800]c[U+034F]"),
    ],
)
def test_what_nobody_would_see_is_written_out(text, shown):
    assert show_hidden(text) == shown
