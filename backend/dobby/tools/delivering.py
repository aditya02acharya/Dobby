"""What every tool that stores a version of a deliverable needs: finding it, and telling of it."""

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, DeliverableVersion
from dobby.deliverables.formats import WEB_PAGES, ending
from dobby.deliverables.service import Deliverables
from dobby.deliverables.versions import AGENT

from .base import ToolResult

_ANSWER = frozenset({DeliverableKind.ANSWER})
_ANY_FORM = _ANSWER | {  # what is read, looked at or tried out
    DeliverableKind.DOCUMENT,
    DeliverableKind.ANALYSIS,
    DeliverableKind.EXPERIMENT,
    DeliverableKind.DESIGN,
}
NOTE = Field(default="", max_length=500, description="What changed, in a few words.")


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

    `usual` is what such a file is when the model names no `kind`. A web page comes first in the
    place of a page that an older job promised. Otherwise it may be the form that was chosen for
    whatever was to be read or used, and it is never only a picture in another file. A text that no
    document was promised for is the answer, which is also what triage promises when it is unsure.
    """
    missing = [each for each in await deliverables.of_job(job_id) if not each.current_version]
    wanted = [{kind or usual}]
    if ending(filename) in WEB_PAGES:
        page = [{DeliverableKind.INTERACTIVE}, _ANY_FORM, {DeliverableKind.SOFTWARE}]
        wanted = [{kind}, *page] if kind else page
    elif kind is None and usual == DeliverableKind.DOCUMENT:
        wanted.append(_ANSWER)
    for kinds in wanted:
        found = [each for each in missing if each.kind in kinds]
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
    if version.number <= deliverable.current_version:  # as it was before this call
        text = f"{filename} is the same as version {version.number}: nothing in it has changed."
    if missing := [each.filename for each in now if not each.current_version]:
        text += f" Not written yet: {', '.join(missing)}."
    return ToolResult(text, data)


def last_own(deliverable: Deliverable) -> int | None:
    """What the agent started from. Whatever a person changed after it is merged in."""
    own = [each.number for each in deliverable.versions if each.author == AGENT]
    return max(own, default=deliverable.current_version or None)
