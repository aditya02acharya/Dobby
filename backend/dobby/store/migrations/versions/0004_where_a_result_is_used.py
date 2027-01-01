"""where a result is used, and what to know beside it

Revision: 0004
Follows: 0003

Only adds. A file of an earlier job is used in the app, as all were shown until now, and has nothing
beside it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A change of a table must not meet rows whose references are still to be checked.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for name, type_, before in (("used", sa.String(40), "here"), ("beside", sa.Text(), "")):
        column = sa.Column(name, type_, nullable=False, server_default=before)
        op.add_column("deliverables", column)
        # Who adds a file says it from now on, as with every other column.
        op.alter_column("deliverables", name, server_default=None)


def downgrade() -> None:
    raise NotImplementedError("There is no way back from 0004. Restore a backup from before it.")
