"""What is left open of a job, made up without a database: for the parts of the digest that only
read records."""

from collections.abc import Sequence
from dataclasses import fields, replace
from itertools import count
from typing import Any, ClassVar

from dobby.checks.causes import causes
from dobby.checks.context import CheckContext
from dobby.checks.disclosures import Told
from dobby.checks.fallback import digest_of
from dobby.checks.left_open import LeftOpen
from dobby.checks.matters import open_matters
from dobby.checks.plan import PlannedCheck
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope
from dobby.contract import (
    ActionStatus,
    CheckMethod,
    CheckStatus,
    ClaimKind,
    ClauseOrigin,
    DeliverableKind,
    EndedBy,
    JobMode,
    JobStatus,
    Spot,
    Verb,
)
from dobby.evidence.marks import utf16_offsets
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClaimRow,
    ClauseRow,
    ConflictRow,
    DeliverableRow,
    DeliverableVersionRow,
)
from tests.support.rows import MOMENT, job_row

TEXT = "The hall opens in autumn 2031, as the company wrote. A coach costs 410 euros a day."
_ids = count(1)


class AboutAFile(Checker):
    """Nothing knows this check: it is in no list."""

    key = "made_up"
    name = "Made up"
    description = "What the test says."
    closes_when = "it is so"

    async def run(self, ctx: CheckContext) -> CheckResult:
        raise NotImplementedError


class AboutPermission(AboutAFile):
    key = "made_up_permission"
    scope = Scope.JOB
    is_theirs = True


class SecondOpinion(AboutAFile):
    key = "made_up_opinion"
    is_second_opinion: ClassVar[bool] = True


class AboutALine(AboutAFile):
    key = "made_up_line"
    scope = Scope.CLAUSE


MADE_UP = (AboutAFile, AboutPermission, SecondOpinion, AboutALine)


class Left:
    """Things are added, and `now` says what is left open."""

    def __init__(self, *files: str) -> None:
        self.job = job_row(id="job_1", mode=JobMode.SUBSTANTIAL, round=1, status=JobStatus.PARTIAL)
        self.files = [self._file(name) for name in files or ("Report",)]
        self.versions = {each.id: _version(each) for each in self.files}
        self.clause = ClauseRow(
            id="cls_1", job_id="job_1", number=1, text="Gives the opening date.", required=True,
            origin=ClauseOrigin.READ, round=1,
        )  # fmt: skip
        self.rows: dict[str, Any] = {}
        self.checks: list[tuple[Checker, str, CheckRow | None]] = []
        self.told: list[Told] = []

    def _file(self, title: str) -> DeliverableRow:
        return DeliverableRow(
            id=f"dlv_{next(_ids)}", job_id="job_1", kind=DeliverableKind.DOCUMENT, title=title,
            filename=f"{title.lower()}.md", media_type="text/markdown", current_version=1,
            created_at=MOMENT,
        )  # fmt: skip

    def check(
        self,
        status: CheckStatus = CheckStatus.FAILED,
        *,
        of: Checker | None = None,
        file: int = 0,
        words: str = "",
        **row: Any,
    ) -> CheckRow:
        """`words` of `TEXT` are its place."""
        checker, about = of or AboutAFile(), self.files[file]
        values: dict[str, Any] = {"summary": f"Finding {next(_ids)}.", "ran_at": MOMENT} | row
        values["spots"] = [spot(about.id, words).model_dump(mode="json")] if words else []
        made = CheckRow(
            id=f"chk_{next(_ids)}",
            job_id="job_1",
            runner=checker.key,
            name=checker.name,
            description="",
            method=CheckMethod.REVIEW,
            required=True,
            status=status,
            basis="same",
            deliverable_id=about.id if checker.scope == Scope.DELIVERABLE else None,
            created_at=MOMENT,
            **values,
        )
        self.checks.append((checker, about.id, made))
        return made

    def claim(self, number: int, *inputs: ClaimRow) -> ClaimRow:
        row = ClaimRow(
            id=f"clm_{number}", job_id="job_1", number=number, text="So it is.",
            kind=ClaimKind.CALCULATION if inputs else ClaimKind.FINDING,
            input_ids=[each.id for each in inputs], created_at=MOMENT,
        )  # fmt: skip
        self.rows.setdefault("claims", []).append(row)
        return row

    def conflict(self, id_: str = "cnf_1") -> ConflictRow:
        row = ConflictRow(
            id=id_, job_id="job_1", summary="The sources give two dates.", created_at=MOMENT,
            positions=[
                {"value": "autumn 2031", "source_id": None, "note": ""},
                {"value": "early 2032", "source_id": None, "note": "Newer."},
            ],
        )  # fmt: skip
        self.rows.setdefault("conflicts", []).append(row)
        return row

    def action(self, status: ActionStatus, **values: Any) -> ActionRow:
        row = ActionRow(
            id=f"act_{next(_ids)}", job_id="job_1", tool="send_email", title="Send the offer",
            verb=Verb.SHARE, status=status, destination="partner@example.com", canonical=b"{}",
            fingerprint="f", proposed_at=MOMENT, **values,
        )  # fmt: skip
        self.rows.setdefault("every_action", []).append(row)
        return row

    def now(
        self, status: JobStatus | None = None, ended_by: EndedBy = EndedBy.HANDED_IN
    ) -> LeftOpen:
        records = self._records()
        by_id = {each.id: each for each in self.files}
        planned = [
            PlannedCheck(
                checker,
                Subject(
                    records,
                    deliverable=by_id[about] if checker.scope == Scope.DELIVERABLE else None,
                    clause=self.clause if checker.scope == Scope.CLAUSE else None,
                ),
                "same",
                row,
            )
            for checker, about, row in self.checks
        ]
        found = causes(each for each in planned if not each.is_closed)
        matters = open_matters(records)
        is_open = matters or any(each.settles != "nobody" for each in found)
        decided = JobStatus.PARTIAL if is_open else JobStatus.COMPLETE
        return LeftOpen(records, status or decided, ended_by, found, matters, self.told)

    def _records(self) -> JobRecords:
        values: dict[str, Any] = {each.name: () for each in fields(JobRecords)}
        values |= dict.fromkeys(("round", "went_back_to", "brief", "standing", "limits"))
        values |= {name: {} for name in ("evidence", "looks", "read", "barred", "found_before")}
        values |= {"headline": "", "report": "", "opened": frozenset(), "worked_by": frozenset()}
        values |= {
            "job": self.job,
            "ended_at": MOMENT,
            "clauses": [self.clause],
            "deliverables": self.files,
            "versions": self.versions,
            "failed_versions": {},
            "checks": [row for *_, row in self.checks if row],
        }
        return JobRecords(**values | self.rows)


def _version(row: DeliverableRow) -> DeliverableVersionRow:
    return DeliverableVersionRow(
        deliverable_id=row.id, number=1, author="agent", created_at=MOMENT, sha256="0", size_bytes=1
    )


def spot(file_id: str, words: str, text: str = TEXT) -> Spot:
    start, at = text.index(words), utf16_offsets(text)
    return Spot(
        kind="words", words=words, deliverable_id=file_id, version=1,
        text_start=at(start), text_end=at(start + len(words)),
    )  # fmt: skip


def all_covers(left: LeftOpen) -> Sequence[str]:
    """Each as often as the digest has it."""
    digest = digest_of(left)
    parts = (*digest.asks, *digest.still_to_do, *digest.look_at, *digest.minor)
    return [cover for each in parts for cover in each.covers]


def headed(left: LeftOpen, headline: str) -> LeftOpen:
    return replace(left, headline=headline)
