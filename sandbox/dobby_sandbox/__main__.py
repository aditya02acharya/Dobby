"""Entry point of the container."""

import logging
import sys

import uvicorn

from .app import create_app
from .settings import load_settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        settings = load_settings()
    except (ValueError, OSError) as error:
        sys.exit(f"The sandbox cannot start: {error}")
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",
        port=settings.port,
        access_log=False,
        timeout_graceful_shutdown=3,  # Docker kills the container after ten seconds
    )


if __name__ == "__main__":
    main()
