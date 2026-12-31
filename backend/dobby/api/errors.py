"""One shape for every error: `{"error": {"code", "message", "detail"}}`."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as NoFreeConnection
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dobby.contract import ErrorBody, ErrorDetail
from dobby.core.errors import DobbyError
from dobby.core.ids import new_id

log = logging.getLogger(__name__)

# What Postgres calls a row that refers to nothing, and one that there may be only once.
_GONE_OR_TWICE = frozenset({"23503", "23505"})


def error_response(
    status: int, code: str, message: str, detail: dict[str, Any] | None = None
) -> JSONResponse:
    body = ErrorBody(error=ErrorDetail(code=code, message=message, detail=detail or {}))
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    app.exception_handler(DobbyError)(_dobby_error)
    app.exception_handler(RequestValidationError)(_invalid_request)
    app.exception_handler(HTTPException)(_http_error)
    app.exception_handler(IntegrityError)(_changed_meanwhile)
    app.exception_handler(OperationalError)(_no_database)
    app.exception_handler(NoFreeConnection)(_no_database)


async def _dobby_error(request: Request, error: DobbyError) -> JSONResponse:
    if error.status >= 500:
        log.error(error.message, exc_info=error, extra={"path": request.url.path})
    return error_response(error.status, error.code, error.message, error.detail)


async def _no_database(request: Request, error: Exception) -> JSONResponse:
    log.error("The database did not answer", exc_info=error, extra={"path": request.url.path})
    return error_response(
        503,
        "unavailable",
        "Dobby could not reach its database, so a change may not have been saved. Reload in a "
        "moment. If this goes on, check that the db service is running.",
    )


async def _changed_meanwhile(request: Request, error: Exception) -> JSONResponse:
    """What a route has checked can be gone, or there twice, by the time it is stored. The database
    then refuses it, and nothing of the request was kept. Whatever else it refuses is our fault."""
    if getattr(getattr(error, "orig", None), "sqlstate", None) not in _GONE_OR_TWICE:
        return _unexpected(request.url.path, error)
    log.warning("The database refused a change", exc_info=error, extra={"path": request.url.path})
    return error_response(
        409,
        "conflict",
        "Somebody changed or removed something this needs at the same moment, so nothing was "
        "saved. Reload and try again.",
    )


async def _invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    if error.errors()[0]["type"] == "json_invalid":  # its location is a position in the text
        return error_response(422, "invalid_request", "The request is not valid JSON.")
    # The rejected input is left out, because it may be a passcode or a key.
    problems = [
        {"field": ".".join(str(part) for part in problem["loc"][1:]), "problem": problem["msg"]}
        for problem in error.errors()
    ]
    first = problems[0]
    where = f"{first['field']}: " if first["field"] else ""
    return error_response(
        422, "invalid_request", f"{where}{first['problem']}", {"problems": problems}
    )


async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
    status = HTTPStatus(error.status_code)
    code = status.phrase.lower().replace(" ", "_")
    return error_response(status, code, str(error.detail))


class UnexpectedErrors:
    """Answers when something breaks that nobody foresaw.

    As an exception handler, FastAPI would run it and raise the error again. The server then closes
    the connection without a word, and the next request that a proxy sends over it is lost.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = False

        async def noticing_send(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self._app(scope, receive, noticing_send)
        except Exception as error:
            if scope["type"] != "http" or started:
                raise  # half an answer is out, and only a closed connection tells that it is one
            await _unexpected(scope["path"], error)(scope, receive, send)


def _unexpected(path: str, error: Exception) -> JSONResponse:
    reference = new_id("err")
    log.error("Unexpected error", exc_info=error, extra={"ref": reference, "path": path})
    return error_response(
        500,
        "internal",
        f"Something went wrong inside Dobby. The log has the details under {reference}.",
        {"reference": reference},
    )
