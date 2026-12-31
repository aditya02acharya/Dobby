"""Making one check, whatever goes wrong in it."""

import asyncio
import logging
from dataclasses import replace

from dobby.contract import CheckStatus
from dobby.core.errors import DobbyError, LimitReached, Unavailable
from dobby.gateway.errors import (
    ContentRefused,
    ContextOverflow,
    ImagesUnsupported,
    InvalidAnswer,
    ModelError,
    ModelNotAllowed,
)
from dobby.store.session import DATABASE_AWAY

from .context import CannotCheck, CheckContext
from .registry import Checker, CheckResult, could_not_run

log = logging.getLogger(__name__)

_LONGEST = 20 * 60  # seconds; a check that takes longer is stuck

# A model gave no usable answer, and another one or more money would be a new question.
_ONLY_THIS_QUESTION = (InvalidAnswer, ContextOverflow, ContentRefused, ImagesUnsupported)
_FINISHED = frozenset({CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})


async def make(checker: Checker, ctx: CheckContext) -> CheckResult:
    """The result, or why there is none. An error is never a pass."""
    try:
        async with asyncio.timeout(_LONGEST) as limit:
            result = await checker.run(ctx)
    except CannotCheck as reason:
        return could_not_run(
            reason.message,
            resolution=reason.resolution,
            plain=reason.plain,
            to_do=reason.to_do,
        )
    except DATABASE_AWAY:
        gone = Unavailable("The database could not be reached.")
        return replace(could_not_run(gone.message), needs=gone)
    except _ONLY_THIS_QUESTION as error:
        return could_not_run(error.message)
    # The sandbox or the gateway is down, or a person can settle it.
    except (Unavailable, LimitReached, ModelError, ModelNotAllowed) as error:
        return replace(could_not_run(error.message), needs=error)
    except DobbyError as error:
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
