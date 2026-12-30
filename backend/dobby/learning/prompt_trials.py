"""What the optimiser found out about other wordings of the prompts, kept or rejected."""

from sqlalchemy import select

from dobby.contract import Trial
from dobby.store.session import Database
from dobby.store.tables import TrialRow


class PromptTrials:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def everything(self) -> list[Trial]:
        """The latest first. The `subject` of each is "prompt:<name>@<version>"."""
        query = (
            select(TrialRow)
            .where(TrialRow.subject.startswith("prompt:"), TrialRow.status == "done")
            .order_by(TrialRow.at.desc(), TrialRow.id.desc())
        )
        async with self._database.session() as session:
            return [Trial.model_validate(row) for row in await session.scalars(query)]
