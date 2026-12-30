"""Base types for the public contract."""

from decimal import Decimal
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer

Money = Annotated[Decimal, PlainSerializer(lambda v: format(v, "f"), return_type=str)]
"""US dollars. A string in JSON so that no precision is lost in the browser."""

# A limit or price: money that cannot be negative.
Amount = Annotated[Money, Field(ge=0)]

# Always with a time zone, so that times can be compared.
Timestamp = AwareDatetime


class Contract(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class ErrorDetail(Contract):
    code: str  # stable, for programs
    message: str  # what happened and what to do next, for people
    detail: dict[str, Any] = {}


class ErrorBody(Contract):
    """What every failed request returns."""

    error: ErrorDetail
