"""`GET /jobs/{id}/why/{ref}`: which record a reference names, and what is asked of it."""

import re
from zoneinfo import ZoneInfo

from sqlalchemy import select

from dobby.checks.plan import planned_checks
from dobby.checks.records import load
from dobby.checks.registry import Registry
from dobby.checks.words import shown
from dobby.contract import Person, Why
from dobby.core.errors import NotFound
from dobby.jobs.guesses import open_guesses
from dobby.organisation.access import require_job
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import JobFileRow, ModelRow, StrandRow

from .agreed import line, material, point
from .limits import limit
from .moments import moment
from .records import action, check
from .sheet import Sheet
from .statements import statement

_REF = re.compile(
    r"(?:(?P<claim>c)|(?P<line>l|line )|(?P<point>p)|(?P<event>e))(?P<number>\d{1,9})"
    r"|limit:(?P<limit>[a-z_]+(?:\.[a-z_]+)?)"
    r"|(?P<check>chk_\w+)"
    r"|(?P<action>act_\w+)"
    r"|(?P<material>[A-Z]{1,3})"
)


class Whys:
    def __init__(self, database: Database, preferences: Preferences, registry: Registry) -> None:
        self._database = database
        self._preferences = preferences
        self._registry = registry

    async def of(self, job_id: str, ref: str, person: Person) -> Why:
        settings = await self._preferences.get()
        async with self._database.session() as session:
            await require_job(session, person, job_id)
            records = await load(session, settings, job_id)
            strands = await session.scalars(select(StrandRow).where(StrandRow.job_id == job_id))
            files = select(JobFileRow.letter, JobFileRow.path).where(JobFileRow.job_id == job_id)
            sheet = Sheet(
                session=session,
                records=records,
                checks=[
                    shown(each, each.row)
                    for each in planned_checks(self._registry, records)
                    if each.row
                ],
                guesses=open_guesses(
                    records.clauses,
                    records.questions,
                    records.claims,
                    records.evidence,
                    records.material,
                ),
                strands={each.id: each for each in strands},
                materials=dict((await session.execute(files)).all()),
                names=dict((await session.execute(select(ModelRow.ref, ModelRow.name))).all()),
                zone=ZoneInfo(settings.timezone),
            )
            why = await _explain(sheet, ref)
        if why is None:
            raise NotFound("This is not in the job any more. Reload it.")
        return why


async def _explain(sheet: Sheet, ref: str) -> Why | None:
    found = _REF.fullmatch(ref)
    if found is None:
        return None
    match found.lastgroup:
        case "number" if found["event"]:
            return await moment(sheet, int(found["number"]), lambda other: _explain(sheet, other))
        case "number":
            tell = statement if found["claim"] else line if found["line"] else point
            return await tell(sheet, int(found["number"]))
        case "limit":
            return await limit(sheet, found["limit"])
        case "check":
            return await check(sheet, ref)
        case "action":
            return await action(sheet, ref)
    return await material(sheet, ref)
