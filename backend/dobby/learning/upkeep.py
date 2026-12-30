"""The learning work that nobody waits for."""

from .kept import KeptSentences
from .suggesting import Suggesting
from .trials import Trials


class Upkeep:
    def __init__(self, kept: KeptSentences, suggesting: Suggesting, trials: Trials) -> None:
        self._kept = kept
        self._suggesting = suggesting
        self._trials = trials

    async def run_due(self) -> None:
        """Forget what nobody used for long, learn from finished jobs, and run one waiting trial.

        For the worker's housekeeping, about once a minute, in a task of its own: a trial takes
        minutes. Harmless to cancel, and to run in several workers.
        """
        await self._kept.expire()
        await self._suggesting.run_due()
        await self._trials.run_due()
