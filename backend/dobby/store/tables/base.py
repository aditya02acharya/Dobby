"""Base class and column types shared by every table.

Conventions:
- Rows are typed dataclasses with keyword arguments; an id is generated when the row is created.
- Times are always passed in, because they come from `Clock`.
- Rows have no ORM relationships. Loading is explicit, so nothing queries behind the reader's back.
- References are checked at commit, so rows can be added in any order.
- JSON and array values are replaced, never changed in place: SQLAlchemy would not notice.
- Lists of ids inside one job are arrays. Every row involved is deleted with its job, so a join
  table would add queries without protecting anything.
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, override

from pydantic import BaseModel
from sqlalchemy import (
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
    LargeBinary,
    MetaData,
    Numeric,
    Text,
    TypeDecorator,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSON, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column
from sqlalchemy.sql.operators import OperatorType

from dobby.core.ids import new_id


def storable(text: str) -> str:
    """Postgres refuses NUL and lone surrogates, and web pages contain both."""
    return text.replace("\x00", "\ufffd").encode("utf-8", "replace").decode("utf-8")


def storable_json(value: Any) -> Any:
    match value:
        case str():
            return storable(value)
        case BaseModel():
            return storable_json(value.model_dump(mode="json"))
        case dict():
            return {storable_json(key): storable_json(item) for key, item in value.items()}
        case list() | tuple():
            return [storable_json(item) for item in value]
    return value


class CleanText(TypeDecorator[str]):
    impl = Text
    cache_ok = True

    @override
    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        return None if value is None else storable(value)


class CleanJson(TypeDecorator[Any]):
    """`jsonb`, for data we query or merge."""

    impl = JSONB
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(none_as_null=True)

    @override
    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return storable_json(value)

    @override
    def coerce_compared_value(self, op: OperatorType | None, value: Any) -> Any:
        """Lets `column["key"].astext == "x"` compare text with text, as plain `jsonb` does."""
        return self.impl_instance.coerce_compared_value(op, value)


class VerbatimJson(CleanJson):
    """`json`, which keeps key order: messages are replayed to the model as they arrived."""

    impl = JSON
    cache_ok = True


type JsonDict = dict[str, Any]
Usd = Annotated[Decimal, mapped_column(Numeric(20, 10))]
UsdPerToken = Annotated[Decimal, mapped_column(Numeric(24, 15))]
BlobRef = Annotated[str, mapped_column(info={"blob": True})]  # see store/garbage.py
BlobRefs = Annotated[list[str], mapped_column(info={"blob": True})]


def owned_by(column: str) -> ForeignKey:
    """This row is deleted with the one it belongs to."""
    return _reference(column, "CASCADE")


def refers_to(column: str) -> ForeignKey:
    """This row stays when the one it mentions is deleted, and forgets it."""
    return _reference(column, "SET NULL")


def _reference(column: str, on_delete: str) -> ForeignKey:
    # Checked at commit, so rows of one transaction can be added in any order. Without ORM
    # relationships SQLAlchemy would not know which of them to insert first.
    return ForeignKey(column, ondelete=on_delete, deferrable=True, initially="DEFERRED")


def id_column(prefix: str) -> Mapped[str]:
    return mapped_column(primary_key=True, default_factory=lambda: new_id(prefix))


def job_column(*, index: bool = True) -> Mapped[str]:
    """Everything that belongs to a job is deleted with it."""
    return mapped_column(owned_by("jobs.id"), index=index)


class Base(MappedAsDataclass, DeclarativeBase, kw_only=True, eq=False):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        str: CleanText,
        list[str]: ARRAY(CleanText),
        bytes: LargeBinary,
        datetime: DateTime(timezone=True),
        JsonDict: CleanJson,
        list[JsonDict]: CleanJson,
        dict[str, str]: CleanJson,
        enum.Enum: Enum(
            enum.Enum,
            native_enum=False,
            create_constraint=False,  # the vocabulary grows without a migration
            length=40,
            values_callable=lambda members: [member.value for member in members],
        ),
    }
