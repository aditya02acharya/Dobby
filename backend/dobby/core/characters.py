"""Text on its way to a reader: characters that nobody would see, and what is too long."""

import re
import unicodedata
from itertools import pairwise
from string import whitespace

_ORDINARY = frozenset("\n\r\t")
# These can hide words from a person, or display them in another order, while a program still
# reads them.
_HIDDEN = frozenset({"Cc", "Cf", "Co", "Cs", "Cn"})
# So can these, though Unicode counts them as letters, marks or symbols: fillers, and selectors
# that choose between forms of the character before them.
_UNSEEN = frozenset(
    [
        *(0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0),
        *(*range(0x180B, 0x1810), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0)),
    ]
)
# Ordinary Persian, Indic and emoji text joins what is on both sides of it with one of these.
_JOINERS = frozenset("\u200c\u200d")
_EMOJI_FORMS = frozenset("\ufe0e\ufe0f")
_KEYCAPS = frozenset("0123456789#*")


def show_hidden(text: str) -> str:
    """The text with each hidden character written out, such as `[U+202E]`."""
    if text.isascii() and text.isprintable():
        return text
    # A space before the first one, so that a text cannot start with a joiner.
    return "".join(
        f"[U+{ord(c):04X}]" if _is_hidden(c, previous) else c
        for previous, c in pairwise(f" {text}")
    )


def without_hidden(text: str) -> str:
    """The text without those characters, for words that a person has to be able to judge."""
    return "".join(c for previous, c in pairwise(f" {text}") if not _is_hidden(c, previous))


def _is_hidden(character: str, previous: str) -> bool:
    if character in _ORDINARY:
        return False
    if character in _EMOJI_FORMS:
        return not (previous in _KEYCAPS or _can_be_joined(previous))
    if character in _JOINERS:
        return not (previous in _EMOJI_FORMS or _can_be_joined(previous))
    return ord(character) in _UNSEEN or unicodedata.category(character) in _HIDDEN


def _can_be_joined(character: str) -> bool:
    """Whether something ordinary may join on to it. Never to another joiner: a row of them would
    be a message that nobody sees."""
    return (
        not character.isascii()
        and ord(character) not in _UNSEEN
        and unicodedata.category(character) not in _HIDDEN
    )


def is_one_line(text: str) -> bool:
    """Without line breaks or control characters, which could start a header or a command."""
    return not any(unicodedata.category(c) in {"Cc", "Zl", "Zp"} for c in text)


def cut(text: str, most: int) -> str:
    """At most `most` characters, but never less than one and the "…". A longer text ends after a
    whole word, or inside one that takes up more than half of the room, such as an address."""
    if len(text) <= most:
        return text
    kept = text[: max(1, most - 1)]
    if not text[len(kept)].isspace():
        whole = re.sub(r"\S+\Z", "", kept)
        kept = whole if len(whole) > len(kept) / 2 else kept
    return f"{kept.rstrip(whitespace + ',;:.')}…"
