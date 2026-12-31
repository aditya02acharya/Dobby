"""what an ended job asks, and what somebody answered

Revision: 0003
Follows: 0002

Only adds. A job that ended before has no digest: an empty `digest_basis` says that none was made,
and none is made for it here, because what is open in it is worked out when somebody reads it. Its
checks do not say where a finding is, and its runs do not say what was new in them.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A change of a table must not meet rows whose references are still to be checked.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.create_table(
        "ask_answers",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("ask_id", sa.Text(), nullable=False),
        sa.Column("asked", postgresql.JSONB(), nullable=False),
        sa.Column("answer", sa.Integer(), nullable=True),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("materials", postgresql.JSONB(), nullable=False),
        sa.Column("for_later_runs", sa.Boolean(), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("by", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_ask_answers_job_id"),
            ondelete="CASCADE",
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ask_answers")),
        sa.UniqueConstraint(
            "job_id", "round", "ask_id", name=op.f("uq_ask_answers_job_id_round_ask_id")
        ),
    )
    op.add_column("deliverables", sa.Column("same_as", sa.Text(), nullable=True))
    op.create_index(op.f("ix_deliverables_same_as"), "deliverables", ["same_as"])
    op.create_foreign_key(
        op.f("fk_deliverables_same_as"),
        "deliverables",
        "deliverables",
        ["same_as"],
        ["id"],
        ondelete="SET NULL",
        initially="DEFERRED",
        deferrable=True,
    )
    op.add_column("trigger_deliveries", sa.Column("news", sa.Text(), nullable=True))
    _add("checks", sa.Column("spots", postgresql.JSONB(), nullable=False), "'[]'")
    _add("checks", sa.Column("about", sa.ARRAY(sa.Text()), nullable=False), "'{}'")
    _add("checks", sa.Column("other_reading", sa.Text(), nullable=False), "''")
    _add("checks", sa.Column("own_fault", sa.Boolean(), nullable=False), "false")
    _add("outcomes", sa.Column("digest", postgresql.JSONB(), nullable=False), "'{}'")
    _add("outcomes", sa.Column("digest_basis", sa.Text(), nullable=False), "''")


def _add(table: str, column: sa.Column[Any], nothing: str) -> None:
    """`nothing` is what the rows that are there get. New ones always say what they have."""
    column.server_default = sa.DefaultClause(sa.text(nothing))
    op.add_column(table, column)
    op.alter_column(table, column.name, server_default=None)


def downgrade() -> None:
    raise NotImplementedError("There is no way back from 0003. Restore a backup from before it.")
