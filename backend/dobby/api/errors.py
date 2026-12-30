"""One shape for every error: `{"error": {"code", "message", "detail"}}`."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as NoFreeConnection
from starlette.exceptions import HTTPException

from dobby.contract import ErrorBody, ErrorDetail
from dobby.core.errors import DobbyError
from dobby.core.ids import new_id

log = logging.getLogger(__name__)


def error_response(
    status: int, code: str, message: str, detail: dict[str, Any] | None = None
) -> JSONResponse:
    body = ErrorBody(error=ErrorDetail(code=code, message=message, detail=detail or {}))
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    app.exception_handler(DobbyError)(_dobby_error)
    app.exception_handler(RequestValidationError)(_invalid_request)
    app.exception_handler(HTTPException)(_http_error)
    app.exception_handler(OperationalError)(_no_database)
    app.exception_handler(NoFreeConnection)(_no_database)
    app.exception_handler(Exception)(_unexpected)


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


async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    reference = new_id("err")
    log.error(
        "Unexpected error", exc_info=error, extra={"ref": reference, "path": request.url.path}
    )
    return error_response(
        500,
        "internal",
        f"Something went wrong inside Dobby. The log has the details under {reference}.",
        {"reference": reference},
    )
