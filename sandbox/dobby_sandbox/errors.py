"""Failures with a message a person can act on. The API turns them into the shared error shape."""


class SandboxError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, **detail: object) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class NotAllowed(SandboxError):
    status = 403
    code = "path_not_allowed"


class NotFound(SandboxError):
    status = 404
    code = "not_found"


class Conflict(SandboxError):
    status = 409
    code = "conflict"


class TooLarge(SandboxError):
    status = 413
    code = "too_large"


class CouldNotProcess(SandboxError):
    """The file or request was understood but the work failed: broken file, timeout, bad cell."""

    status = 422
    code = "could_not_process"


class NotStarted(SandboxError):
    """A program of the sandbox itself did not start. Nothing was learned about the file."""

    status = 503
    code = "not_started"


class NoSpace(SandboxError):
    status = 507
    code = "no_space"


class CallerLeft(SandboxError):
    """Nobody reads this answer. It is one so that no traceback of it fills the log."""

    status = 499
    code = "caller_left"
