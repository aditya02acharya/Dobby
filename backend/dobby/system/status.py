"""The system page."""

import asyncio

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby import __version__
from dobby.contract import SystemPart, SystemStatus
from dobby.core.clock import Clock
from dobby.core.config import Settings
from dobby.store.pairing import Pairing
from dobby.store.session import Database
from dobby.store.tables import GatewayRow, WorkerRow

from .alive import SILENT_AFTER
from .heartbeat import WorkerReport

_ANSWER_SECONDS = 5.0
_NOT_SEEN = "Not known while no worker reports."


class SystemReader:
    def __init__(
        self, database: Database, clock: Clock, settings: Settings, pairing: Pairing
    ) -> None:
        self._database = database
        self._pairing = pairing
        self._clock = clock
        self._settings = settings

    async def read(self) -> SystemStatus:
        """Never raises: when something is broken, this page is where people look."""
        strangers = ""
        try:
            async with asyncio.timeout(_ANSWER_SECONDS), self._database.session() as session:
                worker, report = await self._worker(session)
                strangers = await self._pairing.problem(session)
                gateways = _gateways(list(await session.scalars(select(GatewayRow))))
            database = SystemPart(name="Database", ok=True)
        except SQLAlchemyError, OSError, TimeoutError:
            problem = "The database does not answer. Look at the log of the db service."
            database = SystemPart(name="Database", ok=False, detail=problem)
            worker = SystemPart(name="Worker", ok=False, detail="Not known without the database.")
            gateways = SystemPart(name="Gateways", ok=False, detail=worker.detail)
            report = None
        parts = [database, worker, gateways, _sandbox(report)]
        if strangers:  # otherwise there is nothing to say about it
            parts.append(SystemPart(name="Clean-up", ok=False, detail=strangers))
        isolation, isolation_detail = _isolation(report)
        return SystemStatus(
            version=__version__,
            parts=parts,
            isolation=isolation,
            isolation_detail=isolation_detail,
            search=report.search if report else [],
            email_ready=bool(self._settings.smtp_host and self._settings.smtp_from),
        )

    async def _worker(self, session: AsyncSession) -> tuple[SystemPart, WorkerReport | None]:
        row = await session.scalar(select(WorkerRow).order_by(WorkerRow.seen_at.desc()).limit(1))
        silence = self._clock.now() - row.seen_at if row else None
        if row is None or silence is None or silence > SILENT_AFTER:
            since = f" It was last seen at {row.seen_at:%d %B %Y, %H:%M} UTC." if row else ""
            detail = (
                f"No worker is running, so jobs and standing work do not move.{since} "
                "Start the worker service."
            )
            return SystemPart(name="Worker", ok=False, detail=detail), None
        if row.version != __version__:
            detail = (
                f"The worker is version {row.version} and the API is {__version__}. Restart both "
                "from the same image."
            )
            return SystemPart(name="Worker", ok=False, detail=detail), _read(row)
        return SystemPart(name="Worker", ok=True), _read(row)


def _read(row: WorkerRow) -> WorkerReport | None:
    """None when it has not looked yet, or another version wrote it in another form."""
    try:
        return WorkerReport.model_validate(row.report)
    except ValidationError:
        return None


def _sandbox(report: WorkerReport | None) -> SystemPart:
    if report is None:
        return SystemPart(name="Sandbox", ok=False, detail=_NOT_SEEN)
    return SystemPart(name="Sandbox", ok=report.sandbox.ok, detail=report.sandbox.detail)


def _isolation(report: WorkerReport | None) -> tuple[str, str]:
    """Which walls stand around the programs that jobs run, and what a missing one means."""
    if report is None or not report.sandbox.ok:
        return "unknown", "Not known while the sandbox does not answer."
    level, detail = report.sandbox.isolation, report.sandbox.isolation_detail
    if level == "container":
        reduced = (
            "Reduced: programs are held by the container alone. This computer's kernel does not "
            "offer Landlock, which would also keep each job away from the files of the others."
        )
        return level, f"{reduced} {detail}".strip()
    return level, detail


def _gateways(rows: list[GatewayRow]) -> SystemPart:
    broken = [
        f"{row.name}: {row.status_detail or 'no answer'}" for row in rows if row.status == "error"
    ]
    if not rows:
        detail = "None is set up yet, so no job can start. Add one under Models."
        return SystemPart(name="Gateways", ok=False, detail=detail)
    working = len(rows) - len(broken)
    return SystemPart(name="Gateways", ok=working > 0, detail=" ".join(broken))
