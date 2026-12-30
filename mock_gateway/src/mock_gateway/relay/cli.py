"""relay: play a model by hand, or let another agent play it."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from ..request import ToolCall
from ..settings import STRICTNESS
from .conversation import RECENT, previous_turn
from .page import compact_page, full_page
from .store import Answer, Pending, RelayStore
from .validation import check_answer

NOTHING_WAITING = 3
POLL_SECONDS = 0.3


def main(arguments: list[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    store = RelayStore(options.dir)
    try:
        return options.run(store, options)
    except (OSError, ValueError) as error:
        return _fail(str(error))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="relay", description=__doc__)
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path(os.environ.get("RELAY_DIR", ".local/relay")),
        help="queue directory shared with the gateway (default: $RELAY_DIR)",
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    following = commands.add_parser("next", help="print the oldest request waiting for an answer")
    following.add_argument("--model", action="append", help="only this model; may be repeated")
    following.add_argument("--wait", type=float, default=0, metavar="SECONDS")
    following.add_argument("--full", action="store_true", help="everything, not only what is new")
    following.set_defaults(run=_next)

    answering = commands.add_parser("answer", help="answer a request")
    answering.add_argument("n", type=int)
    text = answering.add_mutually_exclusive_group()
    text.add_argument("--text", help="the reply; '-' reads standard input")
    text.add_argument("--text-file", type=Path, metavar="FILE")
    text.add_argument("--json", metavar="FILE", help="a JSON reply; '-' reads standard input")
    answering.add_argument(
        "--tool",
        nargs=2,
        action="append",
        default=[],
        metavar=("NAME", "JSON"),
        help="call a tool; repeat for parallel calls. '@file' reads the arguments from a file",
    )
    answering.add_argument("--finish", choices=("length", "content_filter"), default="")
    answering.add_argument("--strictness", choices=STRICTNESS, help="override the gateway's")
    answering.set_defaults(run=_answer)

    listing = commands.add_parser("list", help="list every request waiting for an answer")
    listing.set_defaults(run=_list)

    showing = commands.add_parser("show", help="print one request in full, answered or not")
    showing.add_argument("n", type=int)
    showing.set_defaults(run=_show)
    return parser


def _next(store: RelayStore, options: argparse.Namespace) -> int:
    models = [name.removeprefix("relay/") for name in options.model or []]
    deadline = time.monotonic() + options.wait
    while not (waiting := store.waiting(models or store.models())):
        if time.monotonic() >= deadline:
            print("No request is waiting.", file=sys.stderr)
            return NOTHING_WAITING
        time.sleep(POLL_SECONDS)
    print(_page(store, waiting[0], options.full), end="")
    return 0


def _page(store: RelayStore, pending: Pending, full: bool) -> str:
    recent = [] if full else store.closed(pending.model, RECENT)
    previous = previous_turn(pending.request, recent)
    return compact_page(pending, previous) if previous else full_page(pending)


def _answer(store: RelayStore, options: argparse.Namespace) -> int:
    pending = store.find(options.n)
    if pending is None:
        return _fail(_why_not_waiting(store, options.n))
    text = _text(options)
    calls = tuple(ToolCall(name, _arguments(value)) for name, value in options.tool)
    strictness = options.strictness or pending.strictness
    problems = check_answer(pending.request, text, calls, options.finish, strictness)
    for problem in problems:
        print(f"{'Error' if problem.blocking else 'Warning'}: {problem.message}", file=sys.stderr)
    if any(problem.blocking for problem in problems):
        return _fail(f"Not sent. Request {options.n} is still waiting.")
    messages = tuple(problem.message for problem in problems)
    store.answer(pending, Answer(text, calls, options.finish, messages))
    print(f"Answered request {options.n} for relay/{pending.model}.")
    return 0


def _why_not_waiting(store: RelayStore, n: int) -> str:
    closed = store.find_closed(n)
    reasons = {
        "answered": "was already answered",
        "cancelled": "was withdrawn: the client stopped waiting",
        "expired": "ran out of time",
    }
    return f"Request {n} {reasons[closed.status] if closed else 'is not waiting for an answer'}."


def _text(options: argparse.Namespace) -> str:
    if options.json:
        source = sys.stdin.read() if options.json == "-" else Path(options.json).read_text()
        return json.dumps(json.loads(source), ensure_ascii=False)
    if options.text_file:
        return options.text_file.read_text()
    return sys.stdin.read() if options.text == "-" else options.text or ""


def _arguments(value: str) -> str:
    return Path(value[1:]).read_text() if value.startswith("@") else value


def _list(store: RelayStore, options: argparse.Namespace) -> int:
    for pending in store.waiting(store.models()):
        age = round(time.time() - pending.received_at)
        print(f"{pending.n}\trelay/{pending.model}\twaiting {age} s")
    return 0


def _show(store: RelayStore, options: argparse.Namespace) -> int:
    if pending := store.find(options.n):
        print(full_page(pending), end="")
        return 0
    closed = store.find_closed(options.n)
    if closed is None:
        return _fail(f"There is no request {options.n}.")
    print(full_page(closed.pending), end="")
    if closed.answer:
        calls = [f"{call.name} {call.arguments}" for call in closed.answer.tool_calls]
        print("\n".join(["\n## Answer given", "", closed.answer.text, *calls]))
    else:
        print(f"\nNot answered: {closed.status}.")
    return 0


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
