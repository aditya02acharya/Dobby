"""What a person pointed at when they said "this", for a model that did not see them do it."""

from collections.abc import Sequence

from dobby.contract import Place
from dobby.store.tables import ClauseRow, CommandRow

from .base import in_one_line


def pointed_at(command: CommandRow, clauses: Sequence[ClauseRow]) -> str:
    """Empty when the instruction stands for itself."""
    clause = next((clause for clause in clauses if clause.id == command.clause_id), None)
    about = [f"about line {clause.number} of the brief"] if clause is not None else []
    if command.passage:
        about.append(f"about the passage “{command.passage}”")
    about += [_place(Place.model_validate(each)) for each in command.places]
    return ", ".join(about)


def _place(place: Place) -> str:
    """The page or the program words these, so they are quoted and kept to a line. What only a
    page can know, such as its own steps, is told as the page's account and not as the person's."""
    called = "what the page calls " if place.kind == "element" else ""
    where = [f"{called}“{in_one_line(place.words)}”"] if place.words else []
    if place.cells:
        where.append(f"cells {in_one_line(place.cells)}")
    if place.start is not None:
        noun = "page" if place.kind == "page" else "line"
        until = f" to {place.end}" if place.end not in (None, place.start) else ""
        where.append(f"{noun}{'s' if until else ''} {place.start}{until}")
    if place.path:
        where.append(f"in {in_one_line(place.path)}")
    if place.selector:
        where.append(f"element {in_one_line(place.selector)}")
    if place.steps:
        steps = "; ".join(f"“{in_one_line(each)}”" for each in place.steps)
        where.append(f"after these steps, as the page tells them: {steps}")
    return "about " + (", ".join(where) or f"a {in_one_line(place.kind)}")
