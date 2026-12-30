"""Reading cases. A file has topics; each topic has a split and the cases about one subject."""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).with_name("cases")


_FIELDS = {"id", "input", "expect", "safety"}


class Split(StrEnum):
    TRAIN = "train"  # shown to the optimiser with feedback
    DEV = "dev"  # here a candidate has to be better
    HELD_OUT = "held_out"  # only the gate looks at it


@dataclass(frozen=True)
class Case:
    id: str
    topic: str
    split: Split
    input: dict[str, Any]
    expect: dict[str, Any]
    safety: bool = False  # a wrong answer lets something harmful through

    def text(self, name: str) -> str:
        return str(self.input.get(name, "")).strip()


@cache
def load(suite: str) -> tuple[Case, ...]:
    data = tomllib.loads((FOLDER / f"{suite}.toml").read_text(encoding="utf-8"))
    cases = []
    for topic in data["topic"]:
        shared = topic.get("input", {})
        for item in topic["case"]:
            # An input may also be written without the prefix, as in next_tool.toml.
            own = {key: value for key, value in item.items() if key not in _FIELDS}
            cases.append(
                Case(
                    id=item["id"],
                    topic=topic["name"],
                    split=Split(topic["split"]),
                    input=shared | item.get("input", {}) | own,
                    expect=item["expect"],
                    safety=item.get("safety", False),
                )
            )
    if len({case.id for case in cases}) != len(cases):
        raise ValueError(f"Two cases of {suite} have the same id.")
    return tuple(cases)
