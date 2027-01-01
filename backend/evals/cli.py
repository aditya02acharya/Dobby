"""The commands of `python -m evals`."""

import argparse
import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dobby.core.config import Settings
from dobby.core.errors import DobbyError
from dobby.core.logs import configure_logging
from dobby.prompts.files import PromptFile, shipped
from dobby.services import Services, build_services
from dobby.store.migrate import wait_for_schema

from . import candidates, commands, offline, page_makers, results
from .cases import Split
from .gate import JUDGED_BY, Paired, decide
from .runner import Run
from .suites import measured, suite_for

_FOLDER = Path("eval-results")


def main(arguments: list[str] | None = None) -> None:
    chosen = _parser().parse_args(arguments)
    try:
        code = chosen.act(chosen)
    except DobbyError as problem:
        sys.exit(problem.message)
    except ModuleNotFoundError as problem:
        if problem.name != "dspy":
            raise
        sys.exit("The optimiser needs DSPy. Install it with: uv sync --extra optimise")
    sys.exit(code)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals", description="Measure prompts, and improve them."
    )
    add = parser.add_subparsers(required=True, metavar="command").add_parser

    listed = add("list", help="the prompts that can be measured, with their number of cases")
    listed.set_defaults(act=_list)

    run = add("run", help="put the cases to a model, with one wording or two")
    _asks_a_model(run)
    run.add_argument("--split", choices=[*Split, "all"], default="all")
    run.add_argument("--candidate", type=Path, help="a prompt file to compare with the one in use")
    run.set_defaults(act=_run)

    pages = add("pages", help="tell whether a model may make pages and drawings")
    _asks_a_model(pages, with_prompt=False)
    pages.set_defaults(act=_pages, prompt=page_makers.FORM)

    promote = add("promote", help="put a prompt file in use if it passes the gate")
    _asks_a_model(promote)
    promote.add_argument("--candidate", type=Path, required=True)
    promote.add_argument(
        "--every-model", action="store_true", help="use it with all models, not only this one"
    )
    promote.set_defaults(act=_promote)

    optimise = add("optimise", help="search for a better wording with GEPA, then apply the gate")
    _asks_a_model(optimise)
    optimise.add_argument("--writer", default="", help="model that writes; by default the same")
    optimise.add_argument("--calls", type=int, default=400, help="cases to answer in the search")
    optimise.add_argument("--keep", action="store_true", help="only write the file, change nothing")
    optimise.set_defaults(act=_optimise)

    back = add("rollback", help="go back to the shipped wording, or to another version")
    back.add_argument("prompt")
    back.add_argument("--model", default="", help="only for this model")
    back.add_argument("--to", default="", metavar="VERSION")
    back.set_defaults(act=_roll_back)

    improver = add("improver", help="try what a version of `learn` suggests")
    _asks_a_model(improver, with_prompt=False)
    improver.add_argument("--candidate", type=Path)
    improver.add_argument("--tasks", type=int, default=12, help="tasks for each sentence")
    improver.set_defaults(act=_improver, prompt="learn")

    export = add("export", help="write the questions as JSONL, for somebody else to answer")
    export.add_argument("prompt")
    export.add_argument("--split", choices=[*Split, "all"], default="all")
    export.add_argument("--candidate", type=Path)
    export.set_defaults(act=_export)

    grade = add("grade", help='grade lines of {"id": …, "answer": …}')
    grade.add_argument("prompt")
    grade.add_argument("answers", type=Path)
    grade.add_argument("--by", default="somebody else", help="who answered")
    grade.add_argument("--candidate", type=Path, help="the wording they were given")
    grade.add_argument(
        "--out", type=Path, default=_FOLDER, help="a folder, or the .json file to write"
    )
    grade.add_argument(
        "--show-all",
        action="store_true",
        help="also tell what went wrong on dev and held-out cases; not for who writes prompts",
    )
    grade.set_defaults(act=_grade)

    compare = add("compare", help="compare two saved results and apply the gate, without a model")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.set_defaults(act=_compare)
    return parser


def _asks_a_model(command: argparse.ArgumentParser, *, with_prompt: bool = True) -> None:
    if with_prompt:
        command.add_argument("prompt")
    command.add_argument("--model", required=True, help='for example "OpenRouter/vendor/model"')
    command.add_argument(
        "--max-usd",
        type=_money,
        default=Decimal(5),
        help="stop at this cost; calls whose cost the gateway does not report cannot be counted",
    )
    command.add_argument("--out", type=Path, default=_FOLDER)


def _money(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        amount = Decimal(0)
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("must be an amount above 0")
    return amount


# --- With a model ------------------------------------------------------------------------------


def _run(chosen: argparse.Namespace) -> int:
    _with_services(
        lambda services: commands.run_cases(
            services,
            _order(chosen),
            print,
            splits=_splits(chosen.split),
            candidate=chosen.candidate,
        )
    )
    return 0


def _pages(chosen: argparse.Namespace) -> int:
    may = _with_services(lambda services: commands.pages(services, _order(chosen), print))
    return 0 if may else 1


def _promote(chosen: argparse.Namespace) -> int:
    passed = _with_services(
        lambda services: commands.promote(
            services,
            _order(chosen),
            print,
            candidate=chosen.candidate,
            every_model=chosen.every_model,
        )
    )
    return 0 if passed else 1


def _optimise(chosen: argparse.Namespace) -> int:
    _with_services(
        lambda services: commands.optimise(
            services,
            _order(chosen),
            print,
            writer=chosen.writer,
            calls=chosen.calls,
            adopt=not chosen.keep,
        )
    )
    return 0  # finding nothing better is a result, not a failure


def _roll_back(chosen: argparse.Namespace) -> int:
    _with_services(
        lambda services: commands.roll_back(
            services, chosen.prompt, print, model=chosen.model, version=chosen.to
        )
    )
    return 0


def _improver(chosen: argparse.Namespace) -> int:
    _with_services(
        lambda services: commands.improver(
            services, _order(chosen), print, candidate=chosen.candidate, tasks=chosen.tasks
        )
    )
    return 0


def _order(chosen: argparse.Namespace) -> commands.Order:
    return commands.Order(chosen.prompt, chosen.model, chosen.out, chosen.max_usd)


def _with_services[T](act: Callable[[Services], Awaitable[T]]) -> T:
    async def work() -> T:
        settings = Settings()
        services = build_services(settings)
        configure_logging("WARNING", services.redactor)
        try:
            await wait_for_schema(services.database)
            await services.prepare()
            return await act(services)
        finally:
            await services.close()

    return asyncio.run(work())


# --- Without one -------------------------------------------------------------------------------


def _list(_: argparse.Namespace) -> int:
    for name in measured():
        suite = suite_for(name)
        counts = ", ".join(f"{len(suite.of(split))} {split}" for split in Split)
        print(f"{name:<26} {len(suite.cases):>3} cases: {counts}")
    return 0


def _export(chosen: argparse.Namespace) -> int:
    suite = suite_for(chosen.prompt)
    prompt = _wording(chosen.prompt, chosen.candidate)
    for line in offline.export(suite, prompt, suite.of(*_splits(chosen.split))):
        print(line)
    return 0


def _grade(chosen: argparse.Namespace) -> int:
    graded = offline.grade(suite_for(chosen.prompt), chosen.answers)
    prompt = _wording(chosen.prompt, chosen.candidate)
    done = Run(chosen.prompt, prompt.version, chosen.by, graded, datetime.now(UTC))
    print(results.describe(done, detailed=tuple(Split) if chosen.show_all else (Split.TRAIN,)))
    keep = results.save_as if results.names_a_file(chosen.out) else results.save
    print(f"Saved as {keep(done, chosen.out)}")
    return 0


def _compare(chosen: argparse.Namespace) -> int:
    baseline, candidate = results.load(chosen.baseline), results.load(chosen.candidate)
    paired = Paired.of(baseline, candidate, suite_for(baseline.prompt).of(*JUDGED_BY))
    decision = decide(paired)
    print(commands.describe_pairs(paired))
    print(commands.describe_decision(decision))
    print(json.dumps({"promote": decision.promote, "objections": decision.objections}))
    return 0 if decision.promote else 1


def _wording(name: str, candidate: Path | None) -> PromptFile:
    return candidates.read(candidate, name) if candidate else shipped()[name]


def _splits(chosen: str) -> tuple[Split, ...]:
    return tuple(Split) if chosen == "all" else (Split(chosen),)
