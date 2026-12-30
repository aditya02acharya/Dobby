"""Small tasks, such as reading a request or shortening a conversation, and which model does them."""

import logging
from collections.abc import Awaitable, Callable

from dobby.budget.errors import BudgetExceeded
from dobby.core.errors import DobbyError

from .kit import UNKNOWN_WINDOW, Hold

log = logging.getLogger(__name__)

type Ask[T] = Callable[[str, int], Awaitable[T]]  # a model, and how many tokens it can read


async def with_helper[T](hold: Hold, own: str, ask: Ask[T]) -> T:
    """What `ask` returns with the small model or, when that fails, with the agent's own.

    Nobody chose the small model for this job, so its trouble must not stop the job.
    """
    small = await _small_model(hold)
    if small and small != own:
        try:
            return await _with(hold, small, ask)
        except BudgetExceeded:
            raise  # another model would cost more
        except DobbyError as error:
            log.warning("%s could not help with %s: %s", small, hold.job_id, error.message)
    return await _with(hold, own, ask)


async def _with[T](hold: Hold, ref: str, ask: Ask[T]) -> T:
    model = await hold.model(ref)
    return await ask(ref, model.context_tokens or UNKNOWN_WINDOW)


async def _small_model(hold: Hold) -> str | None:
    """The model for small tasks, if there is one that this job may use."""
    small = (await hold.kit.preferences.get()).small_model
    limits = await hold.kit.policy.effective(hold.job_id)
    # A person who insists on one model may mean the place their data goes to.
    allowed = not limits.model_locked and (
        not limits.allowed_models or small in limits.allowed_models
    )
    return small if allowed else None
