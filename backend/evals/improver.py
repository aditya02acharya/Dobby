"""Whether a new version of the `learn` prompt learns better than the one before.

Every version gets the same records of finished jobs, proposes lessons, and has them tried on the
same tasks at the same cost. The learning page shows how many of its lessons proved better.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy import delete

from dobby.contract import MemoryKind, MemoryStatus
from dobby.gateway.errors import InvalidAnswer
from dobby.learning.comparison import Comparison, Pair, Tally
from dobby.learning.tasks import all_tasks
from dobby.learning.trials import TASKS, explain, pick
from dobby.prompts.files import PromptFile
from dobby.prompts.schemas import Lesson, Lessons
from dobby.services import Services
from dobby.store.tables import MemoryRow, TrialRow

from .asking import Answerer
from .cases import Case
from .graders.memory import usable_lessons
from .suites import suite_for


@dataclass(frozen=True)
class Outcome:
    problem: str
    lesson: str
    conclusion: str
    explanation: str


async def compare_improver(
    services: Services, answerer: Answerer, prompt: PromptFile, *, tasks: int = TASKS
) -> AsyncIterator[Outcome]:
    for case in suite_for("learn").cases:
        if case.input.get("problem"):
            yield await _solve(services, answerer, prompt, case, tasks)


async def _solve(
    services: Services, answerer: Answerer, prompt: PromptFile, case: Case, tasks: int
) -> Outcome:
    now = services.clock.now()
    subject = f"improver:{prompt.name}@{prompt.version}:{case.id}"
    trial = TrialRow(subject=subject, model=answerer.model, status="done", at=now)
    question = suite_for("learn").ask(prompt, case)
    try:
        lessons = usable_lessons(case, await answerer.ask(question, Lessons, side="learn"))
    except InvalidAnswer:
        lessons = []  # it failed at this record, and the others are still worth trying
    if lessons:
        await _try(services, answerer, trial, lessons[0], tasks)
    else:
        trial.conclusion = Tally(0, 0, 0).conclusion
        trial.explanation = "It proposed nothing that could be kept."
    trial.finished_at = services.clock.now()
    same = (TrialRow.subject == subject, TrialRow.model == answerer.model)
    async with services.database.session() as session:
        # Each version counts once for each problem, however often this is run.
        await session.execute(delete(TrialRow).where(*same))
        session.add(trial)
    return Outcome(case.id, trial.candidate, trial.conclusion, trial.explanation)


async def _try(
    services: Services, answerer: Answerer, trial: TrialRow, lesson: Lesson, tasks: int
) -> None:
    comparison = Comparison(services.database, services.prompts, services.model_client)
    chosen = pick(_as_memory(lesson, trial), all_tasks())[:tasks]
    run_id = f"{answerer.run_id}:{trial.subject}"
    pairs: list[Pair] = []
    for task in chosen:
        await answerer.require_money()
        run = comparison.run(answerer.model, f"- {lesson.text}", [task], run_id)
        pairs += [pair async for pair in run]
    tally = Tally.of(pairs)
    baseline, candidate, unknown = await comparison.cost(run_id)
    trial.candidate = lesson.text
    trial.cases = len(pairs)
    trial.better, trial.worse, trial.same = tally.better, tally.worse, tally.same
    trial.baseline_cost_usd, trial.candidate_cost_usd = baseline, candidate
    trial.results = [pair.as_json() for pair in pairs]
    trial.conclusion, trial.explanation = tally.conclusion, explain(pairs, unknown)


def _as_memory(lesson: Lesson, trial: TrialRow) -> MemoryRow:
    """Only to choose tasks as a real trial does. It is never stored."""
    return MemoryRow(
        kind=MemoryKind(lesson.kind),
        status=MemoryStatus.CANDIDATE,
        text=lesson.text,
        applies_to=lesson.applies_to,
        origin="job",
        created_at=trial.at,
        updated_at=trial.at,
    )
