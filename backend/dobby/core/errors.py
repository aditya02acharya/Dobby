"""Errors a person or another program can act on.

The API turns each one into `{"error": {"code", "message", "detail"}}`. A message says what
happened and what to do next. Packages add their own by subclassing the closest class here.
"""

from typing import Any, ClassVar


class DobbyError(Exception):
    code: ClassVar[str] = "error"
    status: ClassVar[int] = 500  # HTTP status when the error reaches the API

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class Invalid(DobbyError):
    """The request is well formed but asks for something that makes no sense."""

    code = "invalid"
    status = 422


class SignInRequired(DobbyError):
    code = "sign_in_required"
    status = 401


class Forbidden(DobbyError):
    """The person is known and is not allowed to do this."""

    code = "forbidden"
    status = 403


class NotFound(DobbyError):
    """It does not exist, or the person may not know that it does."""

    code = "not_found"
    status = 404


class Conflict(DobbyError):
    """The record changed, or is in a state that rules this out."""

    code = "conflict"
    status = 409


class TooLarge(DobbyError):
    code = "too_large"
    status = 413


class TooManyAttempts(DobbyError):
    code = "too_many_attempts"
    status = 429


class LimitReached(DobbyError):
    """A limit the person or the organisation set stands in the way."""

    code = "limit_reached"
    status = 409


class Unavailable(DobbyError):
    """Something Dobby depends on did not answer."""

    code = "unavailable"
    status = 503
