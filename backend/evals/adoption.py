"""Putting a wording in use after the gate, and leaving a record either way."""

from dobby.contract import PromptVersion
from dobby.core.errors import Conflict
from dobby.prompts.files import PromptFile
from dobby.services import Services
from dobby.store.tables import TrialRow

from .cases import Split
from .gate import Decision, Paired
from .runner import Run

AUTHOR = "evals"


async def record(
    services: Services, baseline: Run, candidate: Run, paired: Paired, decision: Decision
) -> None:
    """The comparison, as the learning page shows it. A rejected wording is on record too."""
    now = services.clock.now()
    worse = paired.gain < 0 and len(paired.worse) > len(paired.better)
    outcome = "worse" if worse else "insufficient evidence"
    row = TrialRow(
        subject=f"prompt:{candidate.prompt}@{candidate.version}",
        status="done",
        model=candidate.model,
        cases=len(paired.pairs),
        better=len(paired.better),
        worse=len(paired.worse),
        same=len(paired.pairs) - len(paired.better) - len(paired.worse),
        baseline_cost_usd=baseline.cost.usd,
        candidate_cost_usd=candidate.cost.usd,
        conclusion="better" if decision.promote else outcome,
        explanation=" ".join(decision.objections) or "It passed the gate.",
        at=now,
        finished_at=now,
    )
    async with services.database.session() as session:
        session.add(row)


async def adopt(
    services: Services,
    prompt: PromptFile,
    paired: Paired,
    baseline: Run,
    candidate: Run,
    scope: str,
) -> None:
    """Store the wording and use it from the next job on: with one model, or `""` for all."""
    held_out = str(Split.HELD_OUT)
    version = PromptVersion(
        name=prompt.name,
        version=prompt.version,
        active=False,
        origin="optimised",
        text=prompt.body,
        score=candidate.of(held_out).score,
        baseline_score=baseline.of(held_out).score,
        cases=len(paired.pairs),
        note=f"Compared with {baseline.version} on {candidate.model}. The scores are held-out.",
        model=scope,
        created_at=services.clock.now(),
    )
    try:
        await services.prompts.save(version)
    except Conflict:
        pass  # stored by an earlier run: the version is made from the words, so they are the same
    await services.prompts.activate(prompt.name, prompt.version, model=scope, by=AUTHOR)
