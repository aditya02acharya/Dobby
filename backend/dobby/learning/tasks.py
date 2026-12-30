"""Small self-contained tasks for trials, with facts that a right answer must and must not hold.

They ship with Dobby and are never shown to the model that suggests what to keep, so no
sentence can have been fitted to them. Everything in them is fictional.
"""

import tomllib
from collections.abc import Collection
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dobby.contract import DeliverableKind

from .phrases import mentions, missing

_FILE = Path(__file__).with_name("tasks.toml")


@dataclass(frozen=True)
class Task:
    id: str
    kind: DeliverableKind
    request: str
    material: str
    must: tuple[tuple[str, ...], ...]  # one of each group has to be in the answer
    must_not: tuple[str, ...] = ()

    def grade(self, answer: str) -> tuple[float, str]:
        """From 0 to 1, and what was missing or wrong. One forbidden statement spoils the answer."""
        if wrong := [phrase for phrase in self.must_not if mentions(answer, phrase)]:
            return 0.0, f'It says "{wrong[0]}", which is wrong here.'
        absent = missing(answer, self.must)
        score = 1 - len(absent) / len(self.must)
        return score, f"It lacks: {', '.join(absent)}." if absent else ""


@cache
def all_tasks() -> tuple[Task, ...]:
    data = tomllib.loads(_FILE.read_text(encoding="utf-8"))
    return tuple(
        Task(
            id=item["id"],
            kind=DeliverableKind(item["kind"]),
            request=item["request"].strip(),
            material=item["material"].strip(),
            must=tuple(tuple(group) for group in item["must"]),
            must_not=tuple(item.get("must_not", ())),
        )
        for item in data["task"]
    )


def unfamiliar(seen: Collection[str]) -> list[Task]:
    return [task for task in all_tasks() if task.id not in seen]
