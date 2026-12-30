"""Keeping what belongs to one job or one person out of a way of working."""

import re

_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w+|https?://|\+?\d[\d ()/-]{7,}\d")
_CAPITAL = re.compile(r"\b[A-Z][a-z]+\w*")
_BEGINNING = re.compile(r"(?:^|\n|[.!?:]\s+)$")


def private_detail(text: str, record: str) -> str | None:
    """A contact detail, or a name that comes from the job. A shared method must hold neither."""
    if contact := _CONTACT.search(text):
        return contact[0]
    for found in _CAPITAL.finditer(text):
        word = re.escape(found[0])
        # Every sentence begins with a capital, so there the word has to be a name in the record:
        # of somebody who said something, or with a surname, or inside a sentence.
        name = (
            rf"(?m)^{word}\b[^:\n]{{0,40}} (?:said|edited|judged)\b|\b{word} [A-Z][a-z]"
            rf"|(?<=[a-z,;] ){word}\b"
            if _BEGINNING.search(text[: found.start()])
            else rf"\b{word}\b"
        )
        if re.search(name, record):
            return found[0]
    return None
