"""Run the gateway, or any other app, inside another project's tests."""

import socket
import threading
import time
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from typing import Literal

import uvicorn
from starlette.types import ASGIApp

from .app import create_app
from .model import Model
from .settings import Settings


@contextmanager
def running_gateway(
    settings: Settings | None = None, extra_models: Iterable[Model] = ()
) -> Generator[str]:
    """Serve on a free local port and yield the root URL, without /v1."""
    with running(create_app(settings or Settings(slow_seconds=1.0), extra_models)) as url:
        yield url


@contextmanager
def running(app: ASGIApp, *, lifespan: Literal["on", "off"] = "off") -> Generator[str]:
    """Serve any app, such as the imitation of a provider, on a free local port."""
    # Without a limit, one unanswered relay request would keep the server and its client for ever.
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", lifespan=lifespan, timeout_graceful_shutdown=1)
    )
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        while not server.started:
            if not thread.is_alive():
                raise RuntimeError("The server did not start; see its log output above.")
            time.sleep(0.01)
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)
