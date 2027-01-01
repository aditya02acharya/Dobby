"""The lines that code puts between the words that a reviewer is shown. They prove nothing."""

import re

ABOVE = "=== What the person reads above the work ==="
HEADLINE = "=== The result in one sentence, as the person reads it above the work ==="


def of_file(described: str) -> str:
    return f"=== File: {described} ==="


def of_part(number: int, parts: int) -> str:
    """Whoever sees one alone would call what stands in another absent, or the end cut off."""
    return (
        f"=== Part {number} of {parts} of a long work. It goes on in the other parts, "
        "which are read separately ==="
    )


NO_WORDS = "=== This file has no words that can be read ==="


def of_picture(number: int, page: int, filename: str, shows: str = "") -> str:
    """`shows` says what of the file it is, where that is no page with a number."""
    if filename:
        shows = f": {filename}, {shows}" if shows else f": page {page} of {filename}"
    return f"=== Picture {number} is attached{shows} ==="


PUT_IN = re.compile(
    rf"^(?:{re.escape(ABOVE)}|{re.escape(HEADLINE)}|{re.escape(NO_WORDS)}|=== File: .* ==="
    r"|=== Picture \d+ is attached.* ==="
    r"|=== Part \d+ of \d+ of a long work\. .* ===)$",
    re.MULTILINE,
)
