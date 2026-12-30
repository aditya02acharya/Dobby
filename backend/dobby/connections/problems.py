"""What can go wrong between Dobby and another system."""

from dobby.core.errors import Conflict, DobbyError


class ConnectionProblem(DobbyError):
    """Nothing happened on the other side."""

    code = "connection_failed"
    status = 502


class Unreachable(ConnectionProblem):
    """No connection, or something answered that is not an MCP server."""


class SignInRefused(ConnectionProblem):
    """The server wants another access token."""

    code = "connection_sign_in_refused"


class CallRefused(ConnectionProblem):
    """The server understood the request and did not carry it out."""

    code = "connection_call_refused"


class NoAnswer(ConnectionProblem):
    """The request was sent and its result is not known. It may have had its effect."""

    code = "connection_no_answer"


class ToolNotUsable(Conflict):
    """The tool is not accepted, has changed since it was, or is gone."""

    code = "tool_not_usable"
