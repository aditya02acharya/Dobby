"""A person's own judgement of a finished job.

Nothing else says independently whether "complete" was right, so learning is measured by it.
"""

from sqlalchemy import select

from dobby.contract import Person, Verdict, VerdictCreate
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.organisation.access import Authority, require_job
from dobby.store.events import EventLog
from dobby.store.job_state import is_final
from dobby.store.session import Database
from dobby.store.tables import OutcomeRow, VerdictRow


class Verdicts:
    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock

    async def give(self, job_id: str, wanted: VerdictCreate, person: Person) -> Verdict:
        """Judge the latest outcome. A second verdict replaces the first."""
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            outcome = await session.scalar(
                select(OutcomeRow)
                .where(OutcomeRow.job_id == job_id, OutcomeRow.round == job.round)
                .order_by(OutcomeRow.decided_at.desc(), OutcomeRow.id.desc())
                .limit(1)
            )
            if not is_final(job) or outcome is None:
                raise Conflict("Wait until the job has ended, then judge its result.")
            verdict = await session.scalar(select(VerdictRow).where(VerdictRow.job_id == job_id))
            now = self._clock.now()
            if verdict is None:
                verdict = VerdictRow(
                    job_id=job_id, outcome_id=outcome.id, correct=wanted.correct, by="", at=now
                )
                session.add(verdict)
            verdict.outcome_id = outcome.id
            verdict.correct, verdict.note = wanted.correct, wanted.note.strip()
            verdict.by, verdict.at = person.name, now
            data = {"correct": verdict.correct}
            await self._events.append(session, job_id, "verdict", data, person.name)
            return Verdict.model_validate(verdict)
