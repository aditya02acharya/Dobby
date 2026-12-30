"""The directory queue shared by the gateway and the relay command.

    $RELAY_DIR/.numbers/<n>               which model request n belongs to
    $RELAY_DIR/<model>/pending/<n>.json   the request, with <n>.md to read it
    $RELAY_DIR/<model>/answers/<n>.json   the answer, picked up by the waiting HTTP call
    $RELAY_DIR/<model>/log.jsonl          every finished exchange, one per line

Files are written under a temporary name and renamed, so a reader never sees half a file.
"""

import json
import os
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..exchange import Exchange
from ..parse_chat import parse_chat
from ..parse_responses import parse_responses
from ..request import ModelRequest, ToolCall, Wire

# The gateway touches a request while its client waits. Older ones lost their gateway.
STALE_AFTER = 60.0


@dataclass(frozen=True)
class Pending:
    n: int
    model: str  # without the "relay/" prefix
    wire: Wire
    received_at: float
    expires_at: float
    strictness: str
    body: dict[str, Any]

    @property
    def request(self) -> ModelRequest:
        return parse_chat(self.body) if self.wire == "chat" else parse_responses(self.body)


@dataclass(frozen=True)
class Answer:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    finish: str = ""
    problems: tuple[str, ...] = ()  # what was wrong but sent anyway
    answered_at: float = field(default_factory=time.time)

    @classmethod
    def load(cls, data: dict[str, Any]) -> Answer:
        return cls(
            text=data["text"],
            tool_calls=tuple(ToolCall(**call) for call in data["tool_calls"]),
            finish=data["finish"],
            problems=tuple(data["problems"]),
            answered_at=data["answered_at"],
        )


@dataclass(frozen=True)
class Closed:
    """One line of the log."""

    pending: Pending
    status: str  # "answered" | "cancelled" | "expired"
    answer: Answer | None


class RelayStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    # The gateway's side

    def submit(
        self, model: str, wire: Wire, body: dict[str, Any], timeout: float, strictness: str
    ) -> Pending:
        now = time.time()
        n = self._next_number(model)
        pending = Pending(n, model, wire, now, now + timeout, strictness, body)
        self._write(self._pending(model, n), asdict(pending))
        return pending

    def attach_page(self, pending: Pending, markdown: str) -> None:
        self._pending(pending.model, pending.n).with_suffix(".md").write_text(markdown)

    def keep_alive(self, pending: Pending) -> None:
        self._pending(pending.model, pending.n).touch()

    def take_answer(self, pending: Pending) -> Answer | None:
        path = self._answer(pending.model, pending.n)
        return Answer.load(json.loads(path.read_text())) if path.exists() else None

    def close(
        self, pending: Pending, status: str, answer: Answer | None, exchange: Exchange | None
    ) -> None:
        line = {
            **asdict(pending),
            "status": status,
            "closed_at": time.time(),
            "answer": asdict(answer) if answer else None,
            "usage": _usage(exchange) if exchange else None,
        }
        with self._log(pending.model).open("a") as log:
            log.write(json.dumps(line) + "\n")
        waiting = self._pending(pending.model, pending.n)
        for path in (waiting, waiting.with_suffix(".md"), self._answer(pending.model, pending.n)):
            path.unlink(missing_ok=True)

    # The command's side

    def models(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and p.name[0] != ".")

    def waiting(self, models: list[str]) -> list[Pending]:
        """Requests that still need an answer, oldest first."""
        found = []
        for model in models:
            for path in (self.root / model / "pending").glob("*.json"):
                pending = self._read(path)
                if pending and not self._answer(model, pending.n).exists():
                    found.append(pending)
        return sorted(found, key=lambda pending: pending.n)

    def find(self, n: int) -> Pending | None:
        """A request that is still waiting for its answer."""
        model = self._model_of(n)
        pending = self._read(self._pending(model, n)) if model else None
        return None if pending is None or self._answer(pending.model, n).exists() else pending

    def answer(self, pending: Pending, answer: Answer) -> None:
        self._write(self._answer(pending.model, pending.n), asdict(answer))

    def closed(self, model: str, last: int | None = None) -> list[Closed]:
        """Finished requests, oldest first, or only the `last` few of them."""
        path = self._log(model)
        if not path.exists():
            return []
        with path.open() as lines:
            return [_closed(json.loads(line)) for line in deque(lines, last)]

    def find_closed(self, n: int) -> Closed | None:
        model = self._model_of(n)
        matches = (closed for closed in self.closed(model or "") if closed.pending.n == n)
        return next(matches, None) if model else None

    # Files

    def _next_number(self, model: str) -> int:
        """Numbers are unique across models, so `relay answer 12` needs no model name."""
        numbers = self.root / ".numbers"
        numbers.mkdir(parents=True, exist_ok=True)
        n = max((int(path.name) for path in numbers.iterdir()), default=0) + 1
        while True:
            try:
                with (numbers / str(n)).open("x") as owner:
                    owner.write(model)
                return n
            except FileExistsError:
                n += 1

    def _model_of(self, n: int) -> str | None:
        path = self.root / ".numbers" / str(n)
        return path.read_text() if path.exists() else None

    def _pending(self, model: str, n: int) -> Path:
        return self.root / model / "pending" / f"{n}.json"

    def _answer(self, model: str, n: int) -> Path:
        return self.root / model / "answers" / f"{n}.json"

    def _log(self, model: str) -> Path:
        return self.root / model / "log.jsonl"

    def _read(self, path: Path) -> Pending | None:
        """None when the request is gone, which can happen between listing and reading."""
        try:
            if time.time() - path.stat().st_mtime > STALE_AFTER:
                return None
            return Pending(**json.loads(path.read_text()))
        except FileNotFoundError:
            return None

    def _write(self, path: Path, value: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}")
        temporary.write_text(json.dumps(value))
        temporary.replace(path)


def _usage(exchange: Exchange) -> dict[str, Any]:
    usage = exchange.usage
    cost = None if usage.cost is None else str(usage.cost)
    return {"prompt": usage.prompt, "completion": usage.completion, "cost_usd": cost}


def _closed(line: dict[str, Any]) -> Closed:
    pending = Pending(**{name: line[name] for name in Pending.__dataclass_fields__})
    answer = Answer.load(line["answer"]) if line["answer"] else None
    return Closed(pending, line["status"], answer)
