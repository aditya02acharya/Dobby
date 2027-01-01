"""What of a digest stays when something was decided about the result, or the result was changed.

No model is asked again. The questions and entries whose findings still stand are kept as they were
written, places are looked up in the present files, and code writes what is new.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from dobby.contract import Ask, Digest, LookAt, Spot, StillToDo
from dobby.evidence.marks import utf16_offsets

from .fallback import came_of_it, digest_of, entry_id
from .left_open import LeftOpen
from .pointing import lines_between, place_in
from .questions import ask_id


@dataclass(frozen=True)
class File:
    version: int
    text: str  # as `DeliverableContent.text`; empty for what is not read as text


def kept(stored: Digest, left: LeftOpen, changed: Mapping[str, File]) -> Digest:
    """`changed` has the files that are not as they were when the digest was made."""
    findings = left.findings
    known = Digest(
        asks=[each for each in stored.asks if each.id == ask_id(each, findings)],
        still_to_do=[
            each for each in stored.still_to_do if each.id == entry_id(each.covers, findings)
        ],
        # Those with a record behind them are written anew.
        look_at=[
            again
            for each in stored.look_at
            if not each.covers and (again := _found_again(each, changed))
        ],
        came_of_it=came_of_it(left) if changed else stored.came_of_it,
    )
    return digest_of(left, known)


def _found_again(place: LookAt, changed: Mapping[str, File]) -> LookAt | None:
    spot = place.spot
    if spot is None or spot.deliverable_id not in changed:
        return place
    file = changed[spot.deliverable_id]
    found = place_in(file.text, spot.words) if spot.words else None
    if found is None:
        return None
    utf16 = utf16_offsets(file.text)
    at = {"version": file.version, "text_start": utf16(found[0]), "text_end": utf16(found[1])}
    if spot.kind == "lines":
        at |= lines_between(file.text, *found)
    return place.model_copy(update={"spot": spot.model_copy(update=at)})


def with_versions(stored: Digest, now: Mapping[str, int]) -> Digest:
    """The same files stand again, under new numbers."""

    def moved(spot: Spot) -> Spot:
        version = now.get(spot.deliverable_id, spot.version)
        return spot.model_copy(update={"version": version})

    def all_moved[Part: (Ask, StillToDo)](parts: list[Part]) -> list[Part]:
        return [each.model_copy(update={"spots": [*map(moved, each.spots)]}) for each in parts]

    return stored.model_copy(
        update={
            "asks": all_moved(stored.asks),
            "still_to_do": all_moved(stored.still_to_do),
            "look_at": [
                each.model_copy(update={"spot": moved(each.spot) if each.spot else None})
                for each in stored.look_at
            ],
        }
    )
