"""Logs as one JSON object a line, with credentials removed."""

import json
import logging
import re
import sys
import traceback
from datetime import UTC, datetime
from typing import Any

_MASK = "[removed]"
_SHAPES = (
    re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\bauthorization\b[\"']?\s*[=:]\s*[\"']?\w+\s+[^\s\"',}]+"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|token|secret|passw(?:or)?d|passcode)\b"
        r"[\"']?\s*[=:]\s*[\"']?[^\s\"',&}]+"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"),  # a JSON web token
    re.compile(r"\bya29\.[\w.-]{8,}"),  # an access token of Google
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),  # user:password in a URL
    # Our own addresses that let whoever has them in. The web server leaves out the same two.
    re.compile(r"(?<=/api/hooks/)[\w-]+|(?<=/site/~)[\w-]+"),
)
_STANDARD = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "taskName",
    "color_message",
}


class Redactor:
    """Removes credentials it has been told about, and anything shaped like one."""

    def __init__(self) -> None:
        self._known: tuple[str, ...] = ()  # replaced whole, because other threads log meanwhile

    def learn(self, secret: str) -> None:
        if len(secret) >= 6:  # shorter values would blank out ordinary words
            # Longest first: one secret can contain another, whose removal would expose the rest.
            self._known = tuple(sorted({*self._known, secret}, key=len, reverse=True))

    def clean(self, text: str) -> str:
        for secret in self._known:
            text = text.replace(secret, _MASK)
        for shape in _SHAPES:
            text = shape.sub(_MASK, text)
        return text


class JsonFormatter(logging.Formatter):
    """Fields passed as `extra={...}` become keys of the object."""

    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": self._redactor.clean(record.getMessage()),
        }
        for name, value in vars(record).items():
            if name not in _STANDARD:
                entry[name] = self._redactor.clean(str(value))
        if record.exc_info and record.exc_info[0]:
            trace = "".join(traceback.format_exception(*record.exc_info))
            entry["trace"] = self._redactor.clean(trace)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(level: str, redactor: Redactor) -> None:
    """Send everything, uvicorn included, through one handler on standard error."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter(redactor))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # These libraries log each request with its full URL, which can carry a key.
    for name in ("httpx2", "httpcore2", "openai", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
