"""Signing in and out."""

from fastapi import APIRouter, Request, Response

from dobby.contract import Session, SignIn
from dobby.organisation.sessions import SESSION_LIFETIME

from .dependencies import SESSION_COOKIE, ServicesDep, SessionToken

router = APIRouter(prefix="/session", tags=["session"])


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/api",
        httponly=True,
        samesite="strict",
        # Plain http is normal on localhost. Behind a proxy only the page's own address tells.
        secure=request.headers.get("origin", "").startswith("https:"),
    )


@router.get("")
async def read_session(services: ServicesDep, token: SessionToken = None) -> Session:
    return await services.sessions.resolve(token)


@router.post("")
async def sign_in(
    attempt: SignIn, services: ServicesDep, request: Request, response: Response
) -> Session:
    person, token = await services.sessions.sign_in(attempt)
    set_session_cookie(request, response, token)
    return Session(person=person, needs_sign_in=False)


@router.delete("", status_code=204)
async def sign_out(services: ServicesDep, response: Response, token: SessionToken = None) -> None:
    if token:
        await services.sessions.end(token)
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict")
