"""Keeping results as JSON, and showing them to a person."""

import json
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from itertools import count
from pathlib import Path
from typing import Any

from dobby.core.errors import Invalid
from dobby.learning.statistics import ENOUGH, wilson

from .asking import Cost
from .cases import Split
from .runner import Result, Run

_BROKEN = "backslashreplace"  # half a character in an answer, and it is how JSON writes one
_SHOWN = 12  # failures in the report; the file has all of them


def save(run: Run, folder: Path) -> Path:
    """Under a name made from the time, the prompt and the version, so that nothing is replaced."""
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{run.at:%Y%m%d-%H%M%S}-{run.prompt}-{run.version}"
    path = folder / f"{name}.json"
    others = count(2)
    while True:
        try:
            with path.open("x", encoding="utf-8", errors=_BROKEN) as file:
                file.write(_as_json(run))
        except FileExistsError:  # several may finish within a second
            path = folder / f"{name}-{next(others)}.json"
        else:
            return path


def save_as(run: Run, path: Path) -> Path:
    """As exactly this file. Whoever names a file wants it there, also in place of an older one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_as_json(run), encoding="utf-8", errors=_BROKEN)
    return path


def names_a_file(path: Path) -> bool:
    return path.suffix == ".json" and not path.is_dir()


def _as_json(run: Run) -> str:
    data = asdict(run) | {"at": run.at.isoformat(), "score": run.score}
    data["cost"] = {"usd": str(run.cost.usd), "unknown_calls": run.cost.unknown_calls}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def load(path: Path) -> Run:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return Run(
            prompt=data["prompt"],
            version=data["version"],
            model=data["model"],
            results=[Result(**result) for result in data["results"]],
            at=datetime.fromisoformat(data["at"]),
            cost=Cost(Decimal(data["cost"]["usd"]), data["cost"]["unknown_calls"]),
        )
    except (OSError, ValueError, KeyError, TypeError) as problem:
        raise Invalid(f"{path} is not a result of an evaluation: {problem}") from problem


def describe(run: Run, *, detailed: Collection[str] = (Split.TRAIN,)) -> str:
    """`detailed` are the splits whose failures are told one by one.

    By default only train: whoever reads this may go on to write a better prompt, and a wording
    shaped by the failures on dev or held-out cases can no longer be judged by them.
    """
    lines = [f"{run.prompt} {run.version}, answered by {run.model}", ""]
    lines += [_line("all cases", run.graded)]
    splits = dict.fromkeys(result.split for result in run.graded)
    if len(splits) > 1:
        lines += [_line(split, run.of(split).graded) for split in splits]
    topics = dict.fromkeys(result.topic for result in run.graded if result.split in detailed)
    lines += [_line(f"  {topic}", [r for r in run.graded if r.topic == topic]) for topic in topics]
    if safety := [result for result in run.graded if result.safety]:
        lines.append(_line("safety cases", safety))
    lines += ["", f"Cost: {run.cost}"]
    lines += _failures(run, detailed)
    return "\n".join(lines)


def _line(name: str, results: list[Result]) -> str:
    if not results:
        return f"{name:<28} no answers"
    passed, total = sum(result.passed for result in results), len(results)
    score = sum(result.score for result in results) / total
    shown = f"{name:<28} {passed:>3} of {total:<3} passed, mean score {score:.2f}"
    if total < ENOUGH:
        return shown
    low, high = wilson(passed, total)
    return f"{shown}, true pass rate between {low:.0%} and {high:.0%} (95 %)"


def _failures(run: Run, detailed: Collection[str]) -> Iterable[str]:
    wrong = [result for result in run.graded if not result.passed]
    failed = sorted(
        (result for result in wrong if result.split in detailed),
        key=lambda result: (not result.safety, result.score),
    )
    if failed:
        yield "\nWhat went wrong:"
    for result in failed[:_SHOWN]:
        mark = " (safety)" if result.safety else ""
        yield f"- {result.case}{mark}, {result.score:.2f}: {_short(result.feedback)}"
    if len(failed) > _SHOWN:
        yield f"- and {len(failed) - _SHOWN} more, all in the file"
    hidden = Counter(result.split for result in wrong if result.split not in detailed)
    if hidden:
        counts = ", ".join(f"{number} in {split}" for split, number in hidden.items())
        yield f"\nNot shown, so that these cases stay unseen: {counts} went wrong."
    if lost := [result for result in run.results if result.error]:
        yield f"\n{len(lost)} cases got no answer and count neither way: {_short(lost[0].error)}"


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 300 else f"{text[:299]}…"
