"""A job about electric buses that has read two sources, which agree on some things only."""

from dataclasses import dataclass

from dobby.contract import DeliverableKind, SourceKind
from dobby.services import Services
from dobby.store.tables import JobRow, SourceRow

from .rows import MOMENT, job_row

PROGRAMME = """# Electric bus programme

By 12 September 2026 the city had taken delivery of 120 electric buses.
The programme may cost up to 49.4 million euros.
"""
AUDIT = """# Audit of the electric bus programme

Of the 120 buses delivered, 104 were in passenger service on 12 September 2026.
Sixteen buses are parked at Harrow Lane because its char-
gers have not been connected. The buses did not cause the delay.
"""


@dataclass(frozen=True)
class Desk:
    services: Services
    job: JobRow

    async def deliver(self, text: str, filename: str = "report.md") -> str:
        """The id of a deliverable with this text as its next version."""
        deliverables = self.services.deliverables
        known = await deliverables.of_job(self.job.id)
        row = next((each for each in known if each.filename == filename), None)
        row = row or await deliverables.create(
            self.job.id, DeliverableKind.DOCUMENT, "Buses", filename
        )
        await deliverables.write(self.job.id, row.id, text.encode())
        return row.id


async def open_desk(services: Services) -> Desk:
    job = job_row(model="gateway/writer")
    async with services.database.session() as session:
        session.add(job)
        await session.flush()
        for number, (title, text) in enumerate(
            [("Electric bus programme", PROGRAMME), ("Audit", AUDIT)], start=1
        ):
            sha = await services.blobs.put_text(text)
            session.add(
                SourceRow(
                    job_id=job.id,
                    number=number,
                    kind=SourceKind.WEB,
                    title=title,
                    url=f"https://velmora.example/{number}",
                    retrieved_at=MOMENT,
                    sha256=sha,
                    text_sha256=sha,
                )
            )
    return Desk(services, job)
