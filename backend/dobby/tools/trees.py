"""The files of a project as a list that a model can read, however many there are."""

from collections import Counter
from collections.abc import Sequence

from dobby.contract import Member

_MOST_LINES = 200


def tree(members: Sequence[Member], folder: str = "") -> str:
    """Every file under `folder` with its size, or its folders with how much is in each."""
    prefix = f"{folder.strip('/')}/" if folder.strip("/") else ""
    inside = [member for member in members if member.path.startswith(prefix)]
    if len(inside) <= _MOST_LINES:
        return "\n".join(f"{member.path} ({member.size_bytes:,} bytes)" for member in inside)
    depth = 1
    lines = _folders(inside, prefix, depth)
    while len(deeper := _folders(inside, prefix, depth + 1)) <= _MOST_LINES and deeper != lines:
        lines, depth = deeper, depth + 1
    left = len(lines) - _MOST_LINES
    return "\n".join([*lines[:_MOST_LINES], *([f"and {left:,} more"] if left > 0 else [])])


def _folders(members: Sequence[Member], prefix: str, depth: int) -> list[str]:
    """Files down to `depth` folders below `prefix`, and one line for each folder below that."""
    counted: Counter[str] = Counter()
    for member in members:
        parts = member.path.removeprefix(prefix).split("/")
        is_deeper = len(parts) > depth
        counted[prefix + "/".join(parts[:depth]) + "/" * is_deeper] += 1
    return [
        f"{path} ({count:,} files)" if path.endswith("/") else path
        for path, count in counted.items()
    ]
