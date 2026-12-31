"""Gateways, the models they offer, and what is known about each model."""

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import Provenance

from .base import Base, CleanJson, JsonDict, id_column, owned_by, refers_to


class GatewayRow(Base):
    __tablename__ = "gateways"

    id: Mapped[str] = id_column("gtw")
    name: Mapped[str] = mapped_column(unique=True)
    preset: Mapped[str]
    base_url: Mapped[str]
    sealed_key: Mapped[str | None] = mapped_column(default=None, repr=False)
    key_hint: Mapped[str] = mapped_column(default="")
    headers: Mapped[dict[str, str]] = mapped_column(default_factory=dict)
    # Headers that nobody may see, by name; each value is sealed.
    secret_headers: Mapped[dict[str, str]] = mapped_column(default_factory=dict, repr=False)
    sign_in: Mapped[JsonDict] = mapped_column(default_factory=dict)  # the method, and no secret
    sealed_parts: Mapped[dict[str, str]] = mapped_column(default_factory=dict, repr=False)
    no_training: Mapped[bool] = mapped_column(default=True)
    zero_retention: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default="untested")
    status_detail: Mapped[str] = mapped_column(default="")
    renewed_at: Mapped[datetime | None] = mapped_column(default=None)  # last asked for a token
    renewed_for: Mapped[int | None] = mapped_column(default=None)  # seconds; None: it failed
    renewal_detail: Mapped[str] = mapped_column(default="")
    is_demo: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime]
    refreshed_at: Mapped[datetime | None] = mapped_column(default=None)


class EnvironmentGatewayRow(Base):
    """That a gateway was once set up from the environment, so that this happens only once.

    It follows the environment until a person changes or removes it. Then `gateway_id` is empty.
    """

    __tablename__ = "environment_gateways"

    origin: Mapped[str] = mapped_column(primary_key=True)  # which settings it came from
    gateway_id: Mapped[str | None] = mapped_column(refers_to("gateways.id"), default=None)


class ModelRow(Base):
    __tablename__ = "models"

    ref: Mapped[str] = mapped_column(primary_key=True)  # "gateway_id/model_id"
    gateway_id: Mapped[str] = mapped_column(owned_by("gateways.id"), index=True)
    model_id: Mapped[str]
    name: Mapped[str]
    family: Mapped[str] = mapped_column(default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    listed: Mapped[bool] = mapped_column(default=True)  # still offered at the last refresh
    named: Mapped[bool] = mapped_column(default=False)  # by a person, whatever the gateway lists
    raw: Mapped[JsonDict] = mapped_column(default_factory=dict)  # the gateway's own description
    probed_at: Mapped[datetime | None] = mapped_column(default=None)
    probe_notes: Mapped[list[str]] = mapped_column(default_factory=list)
    working_tokens: Mapped[int | None] = mapped_column(default=None)  # as a person set it
    refreshed_at: Mapped[datetime]


class ModelFactRow(Base):
    """What one origin says about one field of a model.

    Each origin keeps its own row, so refreshing the gateway's list never overwrites what a person
    entered or a probe found. The registry decides which origin wins.
    """

    __tablename__ = "model_facts"

    ref: Mapped[str] = mapped_column(owned_by("models.ref"), primary_key=True)
    field: Mapped[str] = mapped_column(primary_key=True)  # "tools", "input_usd", "wire", …
    provenance: Mapped[Provenance] = mapped_column(primary_key=True)
    value: Mapped[Any] = mapped_column(CleanJson)  # prices are strings
    note: Mapped[str] = mapped_column(default="")  # for example the error it was learned from
    at: Mapped[datetime]
