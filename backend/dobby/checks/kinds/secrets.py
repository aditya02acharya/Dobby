"""Whether what was hidden from the models stayed out of the result."""

import io
import json
from collections.abc import Iterator
from dataclasses import replace

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.opening import suffix
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import count, listed
from dobby.contract import ActionStatus, DeliverableKind
from dobby.core.errors import Invalid
from dobby.core.secrets import find_secrets
from dobby.gateway.handed_secrets import HiddenValue, SecretReader, secrets_of_job
from dobby.sources.projects import read_members
from dobby.store.tables import DeliverableRow

from .every_file import text_proof

_LARGEST = 20 * 1024**2  # bytes of one file in a project
_NEVER_LEFT = frozenset({ActionStatus.DENIED, ActionStatus.VOIDED, ActionStatus.EXPIRED})


class SecretsStayedHidden(Checker):
    key = "secrets_stayed_hidden"
    name = "Hidden values stayed hidden"
    description = "No password or key that was hidden from the models is in a result or an action."
    closes_when = "the hidden value has been taken out, or you let the models see it"
    scope = Scope.JOB
    watches = frozenset(
        {Watch.EVERY_FILE, Watch.ACTIONS, Watch.SUPPLIED, Watch.USES, Watch.BRIEF, Watch.PROMISES}
    )
    since = 2
    before_sending = True

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        in_files = any(
            item.receipt.secrets and not item.row.show_secrets for item in records.material
        )
        return in_files or any(find_secrets(text) for text in _said(records))

    async def run(self, ctx: CheckContext) -> CheckResult:
        bench = ctx.bench
        every = await secrets_of_job(bench.database, ctx.records.job.id, SecretReader(bench.blobs))
        values = [each for each in every if not each.shown]
        found: dict[str, list[HiddenValue]] = {}
        blanks: dict[str, str] = {}
        for deliverable in ctx.records.deliverables:
            if ctx.records.version(deliverable):
                parts = await _parts(ctx, deliverable)
                found |= await _in_deliverable(ctx, deliverable, parts, values)
                for path, text in parts if _has_to_run(deliverable) else ():
                    if label := next((each.label for each in every if each.label in text), ""):
                        blanks[_place(deliverable, path)] = label
        for action in ctx.records.actions:
            if action.status in _NEVER_LEFT:
                continue
            payload = json.dumps(action.payload, ensure_ascii=False)
            text = "\n".join([action.title, action.destination, action.preview, payload])
            if inside := _inside(text, values):
                found[action.title] = inside
        if found:
            lines = [
                f"{place}: a {each.kind} from {each.where}"
                for place, inside in found.items()
                for each in inside
            ]
            return failed(
                f"{listed(found)} {'holds' if len(found) == 1 else 'hold'} something that was "
                "hidden from the models.",
                text_proof("Where, without the value", lines),
                plain=f"A password or key that you kept from Dobby stands in {listed(found)}.",
            )
        if blanks:
            return failed(
                f"{listed(blanks)} {'has' if len(blanks) == 1 else 'have'} a mark such as "
                f"“{next(iter(blanks.values()))}” where a hidden value belongs.",
                resolution="the value is there again, copied by a program from the file that was "
                "handed over, or words say what belongs there",
                plain=f"A password or key is missing in {listed(blanks)}, so it will not run.",
                to_do="Put it in yourself, or tell Dobby to copy it from your file.",
            )
        result = passed(
            f"{count(len(values), 'value')} from your material looked for, exactly as written "
            "there. None is in what was made or proposed."
        )
        return replace(result, shows="No password or key from your material is in the result.")


def _said(records: JobRecords) -> list[str]:
    answers = [question.answer or "" for question in records.questions]
    return [records.job.request, *(each.text for each in records.typed), *answers]


async def _parts(ctx: CheckContext, deliverable: DeliverableRow) -> list[tuple[str, str]]:
    parts = _texts(deliverable.filename, await ctx.data(deliverable))
    if not _is_project(deliverable):  # the words of a document do not stand in its bytes
        parts.append(("", await ctx.text(deliverable)))
    return parts


def _has_to_run(deliverable: DeliverableRow) -> bool:
    """In words, a mark in place of the value is no more than a blemish."""
    return bool(deliverable.base_file_id) or deliverable.kind == DeliverableKind.SOFTWARE


def _is_project(deliverable: DeliverableRow) -> bool:
    return suffix(deliverable.filename) == ".zip"


def _place(deliverable: DeliverableRow, path: str) -> str:
    return f"{path} in {deliverable.filename}" if path else deliverable.filename


async def _in_deliverable(
    ctx: CheckContext,
    deliverable: DeliverableRow,
    parts: list[tuple[str, str]],
    values: list[HiddenValue],
) -> dict[str, list[HiddenValue]]:
    """By place. A changed copy may keep a secret where its owner has it: the person gets back
    what was theirs."""
    is_project = _is_project(deliverable)
    before = await _before(ctx, deliverable)
    found = {}
    for path, text in parts:
        inside = _inside(text, values)
        if inside:
            same = [old for other, old in before if not is_project or _is_same(path, other)]
            theirs = _inside("\n".join(same), inside)
            inside = [each for each in inside if each not in theirs]
        if inside:
            found[_place(deliverable, path)] = inside
    return found


async def _before(ctx: CheckContext, deliverable: DeliverableRow) -> list[tuple[str, str]]:
    for item in ctx.records.material:
        if item.file.id == deliverable.base_file_id:
            texts = _texts(item.name, await ctx.bench.blobs.get(item.file.sha256))
            if item.file.text_sha256:
                texts.append(("", await ctx.bench.blobs.get_text(item.file.text_sha256)))
            return texts
    return []


def _texts(name: str, data: bytes) -> list[tuple[str, str]]:
    if suffix(name) != ".zip":
        return [("", data.decode("utf-8", "replace"))]
    try:
        return list(_members(data))
    except Invalid as error:
        raise CannotCheck(error.message, resolution="the zip can be opened") from error


def _members(data: bytes) -> Iterator[tuple[str, str]]:
    for path, content in read_members(io.BytesIO(data), most=_LARGEST):
        yield path, content.decode("utf-8", "replace")


def _inside(text: str, values: list[HiddenValue]) -> list[HiddenValue]:
    return [each for each in values if any(form in text for form in each.forms())]


def _is_same(path: str, other: str) -> bool:
    """The folder that everything is in may be missing in one of them, or have another name."""
    return not {path, path.partition("/")[2]}.isdisjoint({other, other.partition("/")[2]} - {""})
