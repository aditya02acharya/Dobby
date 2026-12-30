"""Making one check, whatever goes wrong in it."""

import asyncio
import logging
from dataclasses import replace

from dobby.contract import CheckStatus
from dobby.core.errors import DobbyError, Unavailable
from dobby.store.session import DATABASE_AWAY

from .context import CannotCheck, CheckContext
from .registry import Checker, CheckResult, could_not_run

log = logging.getLogger(__name__)

_LONGEST = 20 * 60  # seconds; a check that takes longer is stuck

_FINISHED = frozenset({CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})


async def make(checker: Checker, ctx: CheckContext) -> CheckResult:
    """The result, or why there is none. An error is never a pass."""
    try:
        async with asyncio.timeout(_LONGEST) as limit:
            result = await checker.run(ctx)
    except CannotCheck as reason:
        return could_not_run(reason.message, resolution=reason.resolution)
    except DATABASE_AWAY:
        reason = "The database could not be reached."
        return replace(could_not_run(reason), may_answer_later=True)
    except Unavailable as error:  # the sandbox or the gateway is down
        return replace(could_not_run(error.message), may_answer_later=True)
    except DobbyError as error:  # the budget is used up, the model refused, …
        return could_not_run(error.message)
    except Exception:
        if limit.expired():
            return could_not_run("This check took longer than 20 minutes and was stopped.")
        log.exception("A check stopped on an error", extra={"check": checker.key})
        return could_not_run(
            "This check stopped on an error inside Dobby. The details are in the worker's log."
        )
    if result.status not in _FINISHED:
        raise ValueError(f"{checker.key} returned {result.status}, which is not a result.")
    return result
