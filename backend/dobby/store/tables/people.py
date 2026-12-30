"""People, their sessions, and the settings the organisation chose."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import Role

from .base import Base, JsonDict, id_column, owned_by


class PersonRow(Base):
    __tablename__ = "people"
    __table_args__ = (Index("uq_people_name", text("lower(name)"), unique=True),)

    id: Mapped[str] = id_column("per")
    name: Mapped[str]
    role: Mapped[Role]
    passcode_hash: Mapped[str | None] = mapped_column(default=None, repr=False)
    failed_sign_ins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(default=None)
    desk_seen_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]

    @property
    def has_passcode(self) -> bool:
        return self.passcode_hash is not None


class SessionRow(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True, repr=False)
    person_id: Mapped[str] = mapped_column(owned_by("people.id"), index=True)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class SettingsRow(Base):
    """One row, holding a `contract.Settings`."""

    __tablename__ = "settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    data: Mapped[JsonDict]
    updated_at: Mapped[datetime]
    updated_by: Mapped[str] = mapped_column(default="")
