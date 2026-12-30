"""MCP servers and the exact tool definitions a person accepted."""

from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import Verb

from .base import Base, JsonDict, id_column, owned_by


class ConnectionRow(Base):
    __tablename__ = "connections"

    id: Mapped[str] = id_column("con")
    name: Mapped[str] = mapped_column(unique=True)
    url: Mapped[str]
    sealed_token: Mapped[str | None] = mapped_column(default=None, repr=False)
    status: Mapped[str] = mapped_column(default="untested")
    status_detail: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime]
    refreshed_at: Mapped[datetime | None] = mapped_column(default=None)


class ConnectionToolRow(Base):
    __tablename__ = "connection_tools"

    connection_id: Mapped[str] = mapped_column(owned_by("connections.id"), primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(default="")
    input_schema: Mapped[JsonDict] = mapped_column(default_factory=dict)
    annotations: Mapped[JsonDict] = mapped_column(default_factory=dict)  # the server's own claims
    verb: Mapped[Verb]
    definition_hash: Mapped[str]
    accepted_hash: Mapped[str | None] = mapped_column(default=None)
    accepted_by: Mapped[str | None] = mapped_column(default=None)
    accepted_at: Mapped[datetime | None] = mapped_column(default=None)
    # The definition that was accepted, so that people can see what changed since.
    accepted_definition: Mapped[JsonDict | None] = mapped_column(default=None)
    seen_at: Mapped[datetime]  # when the present definition was first seen

    @property
    def accepted(self) -> bool:
        return self.accepted_hash == self.definition_hash

    @property
    def changed(self) -> bool:
        return self.accepted_hash is not None and not self.accepted
