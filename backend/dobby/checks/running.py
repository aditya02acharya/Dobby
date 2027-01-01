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
from .registry import Checker, CheckResult, Stage, could_not_run

log = logging.getLogger(__name__)

_LONGEST = 20 * 60  # seconds; a check that takes longer is stuck

# A model gave no usable answer, and another one or more money would be a new question.
_NO_USE = (InvalidAnswer, ContextOverflow, ContentRefused)
_FINISHED = frozenset({CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})


async def make(checker: Checker, ctx: CheckContext) -> CheckResult:
    """The result, or why there is none. An error is never a pass. A check in which Dobby itself
    failed says so; one by code, which costs nothing, is tried once more first."""
    result = await _made(checker, ctx)
    if result.own_fault and checker.stage == Stage.CODE:
        return await _made(checker, ctx)
    return result


async def _made(checker: Checker, ctx: CheckContext) -> CheckResult:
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
    except _NO_USE as error:
        return _own_fault(error.message)
    except ImagesUnsupported as error:
        return could_not_run(error.message)
    # The sandbox or the gateway is down, or a person can settle it.
    except (Unavailable, LimitReached, ModelError, ModelNotAllowed) as error:
        return replace(could_not_run(error.message), needs=error)
    except DobbyError as error:
        return could_not_run(error.message)
    except Exception:
        if limit.expired():
            return _own_fault("This check took longer than 20 minutes and was stopped.")
        log.exception("A check stopped on an error", extra={"check": checker.key})
        return _own_fault(
            "This check stopped on an error inside Dobby. The details are in the worker's log."
        )
    if result.status not in _FINISHED:
        raise ValueError(f"{checker.key} returned {result.status}, which is not a result.")
    return result


def _own_fault(why: str) -> CheckResult:
    return replace(could_not_run(why), own_fault=True)
