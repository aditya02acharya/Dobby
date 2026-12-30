"""Whether a new version of the `learn` prompt learns better than the one before.

Every version gets the same records of finished jobs, suggests what to keep, and has it tried on the
same tasks at the same cost. The track record shows how many of its sentences proved better.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy import delete

from dobby.gateway.errors import InvalidAnswer
from dobby.learning.comparison import Comparison, Pair, Tally
from dobby.learning.tasks import all_tasks
from dobby.learning.trials import TASKS, explain, pick
from dobby.prompts.files import PromptFile
from dobby.prompts.schemas import Suggestion, Suggestions
from dobby.services import Services
from dobby.store.tables import TrialRow

from .asking import Answerer
from .cases import Case
from .graders.memory import usable
from .suites import suite_for


@dataclass(frozen=True)
class Outcome:
    problem: str
    sentence: str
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
        found = usable(case, await answerer.ask(question, Suggestions, side="learn"))
    except InvalidAnswer:
        found = []  # it failed at this record, and the others are still worth trying
    if found:
        await _try(services, answerer, trial, found[0], tasks)
    else:
        trial.conclusion = Tally(0, 0, 0).conclusion
        trial.explanation = "It suggested nothing that could be kept."
    trial.finished_at = services.clock.now()
    same = (TrialRow.subject == subject, TrialRow.model == answerer.model)
    async with services.database.session() as session:
        # Each version counts once for each problem, however often this is run.
        await session.execute(delete(TrialRow).where(*same))
        session.add(trial)
    return Outcome(case.id, trial.candidate, trial.conclusion, trial.explanation)


async def _try(
    services: Services, answerer: Answerer, trial: TrialRow, found: Suggestion, tasks: int
) -> None:
    comparison = Comparison(services.database, services.prompts, services.model_client)
    chosen = pick([kind.value for kind in found.kinds], all_tasks())[:tasks]
    run_id = f"{answerer.run_id}:{trial.subject}"
    pairs: list[Pair] = []
    for task in chosen:
        await answerer.require_money()
        run = comparison.run(answerer.model, found.text, [task], run_id)
        pairs += [pair async for pair in run]
    tally = Tally.of(pairs)
    baseline, candidate, unknown = await comparison.cost(run_id)
    trial.candidate = found.text
    trial.cases = len(pairs)
    trial.better, trial.worse, trial.same = tally.better, tally.worse, tally.same
    trial.baseline_cost_usd, trial.candidate_cost_usd = baseline, candidate
    trial.results = [pair.as_json() for pair in pairs]
    trial.conclusion, trial.explanation = tally.conclusion, explain(pairs, unknown)
