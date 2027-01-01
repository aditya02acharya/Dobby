"""All that a job leaves behind: what is open, and what has to be told with the result.

The gate decides from it, `fallback` and `digest` write from it, and both have to account for every
part of it. So each part has a name, which is what `Digest` calls `covers`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from dobby.contract import CheckStatus, EndedBy, JobStatus
from dobby.core.canonical import fingerprint
from dobby.store.tables import ActionRow, ConflictRow

from .causes import Cause
from .disclosures import Told
from .matters import Matter
from .plan import PlannedCheck
from .records import JobRecords
from .words import effect

LIMIT = "matter:limit"
_LOOKED_AT = frozenset({CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})


@dataclass(frozen=True)
class LeftOpen:
    records: JobRecords
    status: JobStatus
    ended_by: EndedBy
    causes: Sequence[Cause]
    matters: Sequence[Matter]
    told: Sequence[Told]
    headline: str = ""  # the agent's own, if it was held against the work

    @cached_property
    def conflicts(self) -> list[ConflictRow]:
        return [each for each in self.records.conflicts if not each.resolved]

    @property
    def is_out_of_time(self) -> bool:
        """The time they gave ended the work, and nobody has said yet that this will do."""
        is_open = LIMIT not in self.records.settled and self.status != JobStatus.COMPLETE
        return self.ended_by == EndedBy.DEADLINE and is_open

    @cached_property
    def findings(self) -> dict[str, str]:
        """What each open part says, by its name. A part that says something else is another one."""
        checks = {
            f"check:{each.row.id}": found(each)
            for cause in self.causes
            for each in cause.checks
            if each.row
        }
        return {
            **checks,
            **{each.cover: _said(each) for each in self.matters},
            **{f"conflict:{each.id}": each.summary for each in self.conflicts},
            **{each.key: each.text for each in self.told},
            **({LIMIT: self.ended_by} if self.is_out_of_time else {}),
        }

    @cached_property
    def basis(self) -> str:
        """Hash of what a digest is made from."""
        versions = {each.id: each.current_version for each in self.records.deliverables}
        return fingerprint([self.findings, versions, self.status])


def _said(matter: Matter) -> str:
    # The end of the job closes an action that nobody decided on, and the matter stays the same.
    return effect(matter.about) if isinstance(matter.about, ActionRow) else matter.gap.text


def found(check: PlannedCheck) -> str:
    """All that it says: a summary can name the first of many faults. One that could not be made
    says nothing about the work, so it is another one once the work has changed."""
    row = check.row
    if row is None or check.status not in _LOOKED_AT:
        return "not made"
    about = check.basis if check.status == CheckStatus.COULD_NOT_RUN else ""
    return f"{check.status}: {row.summary} {fingerprint([row.proofs, about])[:16]}"
