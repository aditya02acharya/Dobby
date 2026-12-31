"""Work that recurs, and what set it off."""

from datetime import datetime

from sqlalchemy import Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import NotifyWhen

from .base import Base, BlobRef, JsonDict, id_column, owned_by, refers_to


class StandingWorkRow(Base):
    __tablename__ = "standing_work"
    __table_args__ = (
        Index("ix_standing_work_due", "next_run_at", postgresql_where=text("active")),
    )

    id: Mapped[str] = id_column("stw")
    title: Mapped[str]
    request: Mapped[str]
    trigger: Mapped[JsonDict]  # contract.Trigger, without the webhook path
    limits: Mapped[JsonDict]  # as in `jobs`
    model: Mapped[str | None] = mapped_column(default=None)
    notify: Mapped[NotifyWhen] = mapped_column(default=NotifyWhen.ON_CHANGE)
    recipients: Mapped[list[str]] = mapped_column(default_factory=list)
    run_if_missed: Mapped[bool] = mapped_column(default=True)
    ends_at: Mapped[datetime | None] = mapped_column(default=None)
    max_runs: Mapped[int | None] = mapped_column(default=None)
    runs: Mapped[int] = mapped_column(default=0)
    active: Mapped[bool] = mapped_column(default=True)
    end_reason: Mapped[str] = mapped_column(default="")
    paused_at: Mapped[datetime | None] = mapped_column(default=None)  # by Dobby, and nobody looked
    next_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_change: Mapped[str] = mapped_column(default="")
    answers: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.KeptAnswer
    failures: Mapped[int] = mapped_column(default=0)  # failed looks at the watched page, in a row
    # Of the watched page: names its stored text, so that a change can be described.
    last_fingerprint: Mapped[BlobRef] = mapped_column(default="")
    # The webhook token is looked up by hash and sealed so that its address can be shown again.
    hook_token_hash: Mapped[str | None] = mapped_column(unique=True, default=None, repr=False)
    sealed_hook_token: Mapped[str | None] = mapped_column(default=None, repr=False)
    created_by_id: Mapped[str | None] = mapped_column(refers_to("people.id"), default=None)
    created_at: Mapped[datetime]


class TriggerDeliveryRow(Base):
    """One occasion that set work off. The unique key makes a repeated delivery run nothing.

    It waits until `started_at`, when its job is created. Its result is dealt with at `reported_at`.
    """

    __tablename__ = "trigger_deliveries"
    __table_args__ = (
        UniqueConstraint("standing_id", "delivery_key"),
        Index("ix_trigger_deliveries_open", "at", postgresql_where=text("reported_at IS NULL")),
    )

    id: Mapped[str] = id_column("trg")
    standing_id: Mapped[str] = mapped_column(owned_by("standing_work.id"))
    delivery_key: Mapped[str]  # webhook delivery id, scheduled moment, or page fingerprint
    payload: Mapped[JsonDict] = mapped_column(default_factory=dict)
    job_id: Mapped[str | None] = mapped_column(refers_to("jobs.id"), index=True, default=None)
    at: Mapped[datetime]
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    reported_at: Mapped[datetime | None] = mapped_column(default=None)
    told: Mapped[bool] = mapped_column(default=False)  # its result was news for people
    news: Mapped[str | None] = mapped_column(default=None)  # what it found, as people were told
