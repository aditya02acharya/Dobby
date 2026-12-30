"""Refuses requests that are too large before they fill memory or disk.

FastAPI has such a limit, but answers in plain text, which the web app could not show.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dobby.core.errors import TooLarge

from .errors import error_response


class BodyLimit:
    def __init__(self, app: ASGIApp, max_mb: int) -> None:
        self._app = app
        self._max_bytes = max_mb * 1024 * 1024
        self._refusal = error_response(
            TooLarge.status,
            TooLarge.code,
            f"This is larger than {max_mb} MB, the most Dobby accepts at once. Send less, or raise "
            "DOBBY_MAX_UPLOAD_MB.",
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_bytes:
            await self._refusal(scope, receive, send)
            return

        received = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                raise TooLarge("The request is too large.")
            return message

        async def limited_send(message: Message) -> None:
            # Whatever the app made of the interrupted body is replaced by our own answer.
            nonlocal started
            if received <= self._max_bytes or started:
                started = True
                await send(message)

        await self._app(scope, limited_receive, limited_send)
        if received > self._max_bytes and not started:
            await self._refusal(scope, receive, send)
