"""What every tool that stores a version of a deliverable needs: finding it, and telling of it."""

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, DeliverableVersion
from dobby.deliverables import Deliverables
from dobby.deliverables.formats import WEB_PAGES, ending
from dobby.deliverables.versions import AGENT

from .base import ToolResult

NOTE = Field(default="", max_length=500, description="What this version changes, in a few words.")


async def find_deliverable(
    deliverables: Deliverables, job_id: str, filename: str
) -> Deliverable | None:
    return named(await deliverables.of_job(job_id), filename)


async def promised(
    deliverables: Deliverables,
    job_id: str,
    kind: DeliverableKind | None,
    filename: str,
    *,
    usual: DeliverableKind,
) -> Deliverable | None:
    """The one promised file of this kind. What it is called is only known once it exists.

    `usual` is what such a file is when the model names no `kind`. A web page also fills the place
    of a promised page, whatever kind the model takes it for.
    """
    missing = [each for each in await deliverables.of_job(job_id) if not each.current_version]
    page = DeliverableKind.INTERACTIVE if ending(filename) in WEB_PAGES else None
    for wanted in (kind, page) if kind else (page, usual):
        found = [each for each in missing if each.kind == wanted]
        if len(found) == 1:
            return found[0]
    return None


def named(known: Sequence[Deliverable], filename: str) -> Deliverable | None:
    """By file name, also when the model writes it a little differently or gives a path."""
    wanted = _plain(PurePosixPath(filename.strip()).name)
    same = [each for each in known if _plain(each.filename) == wanted]
    stem = [each for each in known if _plain(PurePosixPath(each.filename).stem) == wanted]
    return next(iter(same or stem), None)


def _plain(name: str) -> str:
    """ "Bus report.md", "bus-report.md" and "bus_report.md" are the same file."""
    return re.sub(r"[\s_-]+", " ", name).casefold()


async def stored(
    deliverables: Deliverables, job_id: str, deliverable: Deliverable, version: DeliverableVersion
) -> ToolResult:
    now = await deliverables.of_job(job_id)
    filename = next(each.filename for each in now if each.id == deliverable.id)
    data = {
        "deliverable_id": deliverable.id,
        "filename": filename,
        "version": version.number,
    }
    text = f"Stored {filename} as version {version.number}."
    if missing := [each.filename for each in now if not each.current_version]:
        text += f" Not written yet: {', '.join(missing)}."
    return ToolResult(text, data)


def last_own(deliverable: Deliverable) -> int | None:
    """What the agent started from. Whatever a person changed after it is merged in."""
    own = [each.number for each in deliverable.versions if each.author == AGENT]
    return max(own, default=deliverable.current_version or None)
