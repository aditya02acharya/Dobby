"""Noting where something in a file looks like a secret. The value itself is never noted."""

import time

from dobby.contract import Missing, Secret
from dobby.core.secrets import PRIVATE_KEY, as_written, find_secrets
from dobby.sources.projects import MOST_SEARCHED, read_members

from .document import Extracted
from .kinds import Given, Kind, recognise

_MOST = 200  # noted for one file or member; what is hidden is all of them
_LONG_ENOUGH = 12  # characters, to show the last four


def with_secrets(read: Extracted, given: Given) -> Extracted:
    if read.refused:
        return read
    missing = [*read.receipt.missing]
    if recognise(given) == Kind.PROJECT:
        if not read.readable:
            return read
        found, searched = _in_members(given)
        if searched < read.receipt.total:
            text = f"Dobby looked for passwords and keys in {searched:,} of its files."
            missing.append(Missing(text=text))
    else:
        # What cannot be read, such as a damaged notebook, can still be printed by a program.
        found = _in_text(read.text)
        source = as_written(given.data)
        if source != read.text:
            found += _in_text(source, besides=read.text)
    receipt = read.receipt.model_copy(update={"secrets": found, "missing": missing})
    return read.model_copy(update={"receipt": receipt})


def _in_members(given: Given) -> tuple[list[Secret], int]:
    """Also how many files were looked into. Small ones come first: settings and keys are."""
    found: list[Secret] = []
    if not given.path:
        return found, 0
    size = number = 0
    for name, data in read_members(given.path, most=MOST_SEARCHED):
        if b"\x00" not in data[:8192]:
            size += len(data)
            if size > MOST_SEARCHED or time.process_time() > given.until:
                break
            found += _in_text(data.decode("utf-8", "replace"), name)
        number += 1
    return sorted(found, key=lambda each: (each.member, each.line)), number


def _in_text(text: str, member: str = "", *, besides: str = "") -> list[Secret]:
    """Without the values that stand in `besides` as well."""
    noted = []
    line, counted = 1, 0
    for each in find_secrets(text)[:_MOST]:
        line += text.count("\n", counted, each.start)
        counted = each.start
        value = text[each.start : each.end]
        if value in besides:
            continue
        shown = len(value) >= _LONG_ENOUGH and each.kind != PRIVATE_KEY
        last = value[-4:] if shown else ""
        noted.append(Secret(kind=each.kind, member=member, line=line, last=last))
    return noted
