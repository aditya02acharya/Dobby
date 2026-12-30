"""One event of a job, with what it names looked up."""

from dataclasses import dataclass
from typing import Any

from dobby.checks.words import listed, quoted
from dobby.contract import CommandKind
from dobby.store.tables import CommandRow, EventRow, StrandRow

from .sheet import NOT_PEOPLE, Sheet
from .words import capital


@dataclass(frozen=True)
class Moment:
    sheet: Sheet
    event: EventRow
    command: CommandRow | None  # the instruction it is about

    @property
    def data(self) -> dict[str, Any]:
        return self.event.data

    def text(self, key: str) -> str:
        value = self.data.get(key)
        return value if isinstance(value, str) else ""

    def number(self, key: str) -> int:
        value = self.data.get(key)
        return value if isinstance(value, int) else 0

    @property
    def is_by_a_person(self) -> bool:
        return self.event.actor not in NOT_PEOPLE

    @property
    def who(self) -> str:
        return self.event.actor if self.is_by_a_person else "Dobby"

    @property
    def words(self) -> str:
        """Of the instruction, or what it was when there were none."""
        if self.command and self.command.text:
            return quoted(self.command.text)
        kind = self.command.kind if self.command else self.text("kind") or CommandKind.STEER
        return quoted(capital(kind.replace("_", " ")))

    @property
    def strand(self) -> StrandRow | None:
        return self.sheet.strands.get(self.text("strand_id"))

    @property
    def materials(self) -> str:
        letters = self.data.get("letters") or [self.text("letter")]
        named = self.sheet.materials
        return listed(f"{each}, {named[each]}" if each in named else each for each in letters)

    @property
    def deliverable(self) -> str:
        found = (
            each.title
            for each in self.sheet.records.deliverables
            if each.id == self.text("deliverable_id")
        )
        return quoted(self.text("title") or next(found, "a file"))

    @property
    def ref(self) -> str:
        """The record that it is about, when that can be explained itself."""
        records = self.sheet.records
        if self.event.type.startswith("claim."):
            return f"c{self.number('number')}"
        for id_ in (self.text("check_id"), self.text("action_id")):
            if id_:
                return id_
        lines = (f"l{e.number}" for e in records.clauses if e.id == self.text("clause_id"))
        points = (f"p{e.number}" for e in records.questions if e.id == self.text("question_id"))
        return next(lines, "") or next(points, "") or self.text("letter")
