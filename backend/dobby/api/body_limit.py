"""Refuses requests that are too large before they fill memory or disk.

Only files may be large. FastAPI has such a limit, but answers in plain text, which the web app
could not show.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dobby.core.errors import TooLarge

from .errors import error_response

_FILES = "/api/files"
_MOST_IN_A_FORM = 50  # MB; a form is written to a small disk in memory first
_MOST_OTHERWISE = 2


class BodyLimit:
    def __init__(self, app: ASGIApp, max_mb: int) -> None:
        """`max_mb` is for a file that is sent as it is."""
        self._app = app
        self._max_mb = max_mb

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        most = self.most(scope)
        max_bytes = most * 1024 * 1024
        refusal = error_response(TooLarge.status, TooLarge.code, _words(scope, most))
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            await refusal(scope, receive, send)
            return

        received = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > max_bytes:
                raise TooLarge("The request is too large.")
            return message

        async def limited_send(message: Message) -> None:
            # Whatever the app made of the interrupted body is replaced by our own answer.
            nonlocal started
            if received <= max_bytes or started:
                started = True
                await send(message)

        await self._app(scope, limited_receive, limited_send)
        if received > max_bytes and not started:
            await refusal(scope, receive, send)

    def most(self, scope: Scope) -> int:
        """In megabytes."""
        if scope["path"].rstrip("/") != _FILES:
            return _MOST_OTHERWISE
        return self._max_mb if scope["method"] == "PUT" else min(_MOST_IN_A_FORM, self._max_mb)


def _words(scope: Scope, most: int) -> str:
    if scope["path"].startswith(_FILES) and scope["method"] == "POST":
        return (
            f"This is larger than {most} MB, the most a form may bring. Send the file itself, with "
            "PUT and its name in the address."
        )
    if scope["path"].startswith(_FILES):
        return (
            f"This is larger than {most} MB, the most Dobby takes in one file. Leave out what is "
            "not needed, or split it."
        )
    return f"This is larger than {most} MB, the most Dobby takes here. Send it as a file instead."
