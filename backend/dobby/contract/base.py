"""Base types for the public contract."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PlainSerializer

Money = Annotated[Decimal, PlainSerializer(lambda v: format(v, "f"), return_type=str)]
"""US dollars. A string in JSON so that no precision is lost in the browser."""

Timestamp = datetime


class Contract(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class ErrorDetail(Contract):
    code: str  # stable, for programs
    message: str  # what happened and what to do next, for people
    detail: dict[str, Any] = {}


class ErrorBody(Contract):
    """What every failed request returns."""

    error: ErrorDetail
