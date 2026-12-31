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


PUT_IN = re.compile(
    rf"^(?:{re.escape(ABOVE)}|{re.escape(HEADLINE)}|=== File: .* ==="
    r"|=== Part \d+ of \d+ of a long work\. .* ===)$",
    re.MULTILINE,
)
