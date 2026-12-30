"""Small pieces of text that a person reads about a file."""

from collections.abc import Iterable, Sequence

_LINES = 60
_LONGEST_LINE = 500


def count(number: int, noun: str, plural: str = "") -> str:
    """ "1 page", "3,012 pages"."""
    return f"{number:,} {noun if number == 1 else plural or f'{noun}s'}"


def joined(words: Sequence[str]) -> str:
    """ "A", "A and B", "A, B and C"."""
    return " and ".join(filter(None, [", ".join(words[:-1]), *words[-1:]]))


def numbered(noun: str, numbers: Iterable[int]) -> str:
    """ "Page 3", "Pages 2, 7 and 40 to 55"."""
    ranges: list[list[int]] = []
    for number in sorted(numbers):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    words = []
    for first, last in ranges[:20]:
        words += [str(first)] if first == last else [f"{first} to {last}"]
        if last == first + 1:
            words[-1:] = [str(first), str(last)]
    if len(ranges) > 20:
        words.append("more")
    single = len(ranges) == 1 and ranges[0][0] == ranges[0][1]
    return f"{noun} {joined(words)}" if single else f"{noun}s {joined(words)}"


def beginning(text: str) -> tuple[str, int]:
    """The first lines, and how many follow."""
    lines = text.split("\n")
    shown = [line[:_LONGEST_LINE] for line in lines[:_LINES]]
    return "\n".join(shown), len(lines) - len(shown)
