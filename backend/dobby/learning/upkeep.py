"""The learning work that nobody waits for."""

from .lessons import Lessons
from .memories import Memories
from .trials import Trials


class Upkeep:
    def __init__(self, memories: Memories, lessons: Lessons, trials: Trials) -> None:
        self._memories = memories
        self._lessons = lessons
        self._trials = trials

    async def run_due(self) -> None:
        """Forget what has expired, learn from finished jobs, and run one waiting trial.

        For the worker's housekeeping, about once a minute, in a task of its own: a trial takes
        minutes. Harmless to cancel, and to run in several workers.
        """
        await self._memories.expire()
        await self._lessons.run_due()
        await self._trials.run_due()
