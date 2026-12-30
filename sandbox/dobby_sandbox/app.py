"""Puts the service together: routes, start and stop, and one shape for every error."""

import contextlib
import logging
from collections.abc import AsyncGenerator
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from .api import health_routes, job_routes
from .errors import CallerLeft, SandboxError
from .service import Service
from .settings import Settings

_log = logging.getLogger("dobby.sandbox")


def create_app(settings: Settings) -> FastAPI:
    service = Service(settings)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with service.running():
            yield

    app = FastAPI(title="Dobby sandbox", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.service = service
    app.include_router(health_routes)
    app.include_router(job_routes)
    app.add_exception_handler(SandboxError, _explain)
    app.add_exception_handler(CallerLeft, _note_departure)
    app.add_exception_handler(ClientDisconnect, _note_departure)  # in the middle of an upload
    app.add_exception_handler(RequestValidationError, _explain_invalid)
    app.add_exception_handler(HTTPException, _explain_http)
    app.add_exception_handler(Exception, _explain_crash)
    return app


def _explain(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, SandboxError)
    return _error(error.status, error.code, error.message, error.detail)


def _note_departure(request: Request, _: Exception) -> JSONResponse:
    _log.info("The caller of %s hung up, so it was ended", request.url.path)
    return _error(CallerLeft.status, CallerLeft.code, "The caller hung up.", {})


def _explain_invalid(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    problems = [f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()]
    return _error(422, "invalid_request", "; ".join(problems), {})


def _explain_http(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)
    code = HTTPStatus(error.status_code).name.lower()
    return _error(error.status_code, code, str(error.detail), {})


def _explain_crash(_: Request, error: Exception) -> JSONResponse:
    # The traceback goes to the log: Starlette raises the error again after this answer.
    answer = _error(500, "internal_error", f"The sandbox failed: {type(error).__name__}.", {})
    answer.headers["Connection"] = "close"  # which the server then does, so nobody may reuse it
    return answer


def _error(status: int, code: str, message: str, detail: dict[str, object]) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "detail": detail}}
    return JSONResponse(body, status_code=status)
