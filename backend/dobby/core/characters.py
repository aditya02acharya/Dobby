"""Characters that change how text reads without being seen."""

import unicodedata

# Joiners belong to ordinary Persian, Indic and emoji text. Everything else in these categories can
# hide words from a person, or display them in another order, while a program still reads them.
_ORDINARY = frozenset("\n\r\t\u200c\u200d")
_HIDDEN = frozenset({"Cc", "Cf", "Co", "Cs", "Cn"})


def show_hidden(text: str) -> str:
    """The text with each hidden character written out, such as `[U+202E]`."""
    if text.isascii() and text.isprintable():
        return text
    return "".join(f"[U+{ord(c):04X}]" if _is_hidden(c) else c for c in text)


def _is_hidden(character: str) -> bool:
    return character not in _ORDINARY and unicodedata.category(character) in _HIDDEN


def is_one_line(text: str) -> bool:
    """Without line breaks or control characters, which could start a header or a command."""
    return not any(unicodedata.category(c) in {"Cc", "Zl", "Zp"} for c in text)
