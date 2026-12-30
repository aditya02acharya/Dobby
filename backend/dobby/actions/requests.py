"""Reading what the agent asked for."""

from typing import Any

from pydantic import BaseModel, ValidationError

from dobby.core.canonical import canonical_json
from dobby.core.errors import Invalid


def read_request[T: BaseModel](kind: type[T], request: dict[str, Any]) -> T:
    """The request, or an error that names each field to correct."""
    try:
        canonical_json(request)
    except (ValueError, RecursionError) as error:  # half a character, NaN, or endless nesting
        raise Invalid("The content has characters or numbers that cannot be sent.") from error
    try:
        return kind.model_validate(request)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, problem['loc'])) or 'request'}: {problem['msg']}"
            for problem in error.errors()
        )
        raise Invalid(f"Correct this and propose it again. {problems}.") from error
