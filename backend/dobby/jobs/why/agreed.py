"""Why a line of the brief, an open point or a use of the material is as it is."""

from collections.abc import Iterator

from dobby.checks.words import quoted
from dobby.contract import CheckStatus, ClauseOrigin, UseOrigin, Why, WhyRest
from dobby.store.tables import ClauseRow, CommandRow

from .sheet import IF_WRONG, NOBODY, Sheet
from .words import judge, result_of

_PENCIL = "No reason was recorded."
_WORDED = ("added", "reworded", "confirmed")


async def line(sheet: Sheet, number: int) -> Why | None:
    row = next((each for each in sheet.records.clauses if each.number == number), None)
    if row is None:
        return None
    said = await sheet.session.get(CommandRow, row.command_id) if row.command_id else None
    changed = await sheet.moment("brief.changed", "clause_id", row.id, last=True, changes=_WORDED)
    job = sheet.records.job
    by, at, seq = (
        (said.by if said else job.requested_by),
        (said.at if said else job.created_at),
        None,
    )
    match row.origin:
        case ClauseOrigin.WRITTEN | ClauseOrigin.CONFIRMED if changed:
            by, at, seq = changed.actor, changed.at, changed.seq
        case ClauseOrigin.KEPT:
            by = f"{row.kept_by}'s preferences" if row.kept_by else "Kept for everybody's jobs"
            at = None  # when the job began says nothing about it
        case ClauseOrigin.ASSUMED:
            by = await sheet.dobby()
    checks = [
        f"By {judge(sheet, each)}: {await result_of(sheet, each)}"
        if each.status not in (CheckStatus.NOT_RUN, CheckStatus.RUNNING)
        else (await result_of(sheet, each)).capitalize()
        for each in sheet.checks
        if each.clause_id == row.id
    ]
    is_open = row.origin == ClauseOrigin.ASSUMED and not row.changed_by
    if row.changed_by:
        checks.insert(0, "Something else was said later, and that counts.")
    elif is_open:
        checks.insert(0, NOBODY if not checks else "Nobody has confirmed it.")
    return Why(
        title=row.text,
        by=by,
        at=at,
        event_seq=seq,
        rests_on=[*_words(sheet, row, said)],
        checked=" ".join(checks) or "No.",
        if_wrong=IF_WRONG[row.changes] if is_open and row.changes else "",
    )


def _words(sheet: Sheet, row: ClauseRow, said: CommandRow | None) -> Iterator[WhyRest]:
    """Those of the person, or what Dobby gave as its reason."""
    if row.origin == ClauseOrigin.ASSUMED:
        yield WhyRest(text=row.why or _PENCIL, guess=not row.changed_by)
    elif row.words:
        yield WhyRest(text=quoted(row.words, most=400))
    elif row.origin == ClauseOrigin.KEPT:
        pass  # it is its own words, which stand above
    elif row.origin == ClauseOrigin.WRITTEN:
        yield WhyRest(text=quoted(row.text, most=400))
    elif row.origin == ClauseOrigin.CONFIRMED:
        yield WhyRest(text=row.why or "A yes to what Dobby assumed.")
    else:
        yield WhyRest(text=quoted(said.text, most=400)) if said else sheet.request()
    for each in row.changed_by:
        yield WhyRest(text=quoted(each["words"], most=400))


async def point(sheet: Sheet, number: int) -> Why | None:
    row = next((each for each in sheet.records.questions if each.number == number), None)
    if row is None:
        return None
    asked = await sheet.moment("question.asked", "question_id", row.id)
    answered = await sheet.moment("question.answered", "question_id", row.id, last=True)
    if row.answer and not row.agreed:
        return Why(
            title=row.text,
            by=row.answered_by or "Somebody",
            at=row.answered_at,
            event_seq=answered.seq if answered else None,
            rests_on=[WhyRest(text=quoted(row.answer, most=400))],
            checked=f"No. It is what {row.answered_by} says.",
        )
    checked = NOBODY
    if row.agreed:
        on = f" on {sheet.day(row.answered_at)}" if row.answered_at else ""
        checked = f"{row.answered_by} said yes to it{on}."
    elif not row.assumption:
        checked = "No. It waits for an answer."
    rests = [WhyRest(text=row.why or _PENCIL, guess=row.is_open and bool(row.assumption))]
    later = next((each for each in sheet.records.questions if each.id == row.replaced_by), None)
    if later:
        rests.append(WhyRest(text=later.assumption or later.text, ref=f"p{later.number}"))
    if row.replaced_by:  # also by a line that somebody took out
        checked = "No. It no longer stands as it was."
    return Why(
        title=row.assumption or row.text,
        by=await sheet.dobby(before=asked.seq if asked else None),
        at=row.asked_at,
        event_seq=asked.seq if asked else None,
        rests_on=rests,
        checked=checked,
        if_wrong="" if row.agreed or row.replaced_by else IF_WRONG[row.changes],
    )


async def material(sheet: Sheet, letter: str) -> Why | None:
    item = next((each for each in sheet.records.material if each.letter == letter), None)
    if item is None:
        return None
    guess = sheet.guess(letter)
    chosen = await sheet.moment("material.changed", "letter", letter, last=True)
    added_with = item.row.command_id
    said = await sheet.session.get(CommandRow, added_with) if added_with else None
    by, at, seq = said.by if said else sheet.records.job.requested_by, item.row.added_at, None
    if item.row.use_origin == UseOrigin.CHOSEN:
        checked = "No. A person chose what it is for."
        if chosen and "use" in chosen.data.get("fields", []):
            by, at, seq = chosen.actor, chosen.at, chosen.seq
    else:
        checked = "Nobody has confirmed what it is for."
    if guess:
        by, checked = await sheet.dobby(before=chosen.seq if chosen else None), NOBODY
        if chosen:
            at, seq = chosen.at, chosen.seq
    return Why(
        title=guess.text if guess else item.name,
        by=by,
        at=at,
        event_seq=seq,
        rests_on=[WhyRest(text=item.name, guess=guess is not None)],
        checked=checked,
        if_wrong=IF_WRONG[guess.changes] if guess else "",
    )
