"""The lead of the rehearsed job: one next step, chosen from what the conversation shows.

Each step is taken when its tool is on offer and the results so far call for it. A tool that is
missing, or fails twice, is passed over, so the job ends with less instead of going round in
circles.
"""

from collections.abc import Callable, Sequence
from typing import Any

from ...reply import Reply
from ...request import ModelRequest
from ...scripting import call, use
from . import story, writing
from .reading import Seen
from .story import Finding, Page

type Step = Callable[[Seen], Reply | None]

_DIFFERENCE_PURPOSE = "Working out the difference between the two counts"
_WORKBOOK_PURPOSE = "Building the workbook"


def lead(request: ModelRequest) -> Reply:
    seen = Seen(request)
    steps = _DIRECT if _is_direct(seen) else _SUBSTANTIAL
    if seen.is_later_round:  # the script has nothing more to say
        steps = (_hands_in_again,)
    for step in steps:
        if reply := step(seen):
            return reply
    return Reply(text="Everything this demonstration does has been done.")


def _is_direct(seen: Seen) -> bool:
    """The engine promises `answer.md` for a question, and the files of the brief otherwise."""
    return story.ANSWER in seen.everything_told


# --- finding and recording ----------------------------------------------------------------------


def _says_what_it_is(seen: Seen) -> Reply | None:
    if seen.results("record_progress") or not seen.may_try("record_progress"):
        return None
    text = story.SCRIPTED if seen.is_rehearsed else story.OTHER_REQUEST
    return use(seen.request, "record_progress", text=text)


def _says_what_it_is_not(seen: Seen) -> Reply | None:
    """A question about the buses is answered at once. Any other is told first what it gets."""
    return None if seen.is_rehearsed else _says_what_it_is(seen)


def _looks_up(*pages: Page) -> Step:
    def step(seen: Seen) -> Reply | None:
        for query in dict.fromkeys(page.search for page in pages):
            wanted = [page for page in pages if page.search == query]
            if not any(seen.address(page) for page in wanted):
                if seen.may_try("search_web", query=query):
                    return use(seen.request, "search_web", query=query)
                continue
            unread = [
                address
                for page in wanted
                if (address := seen.address(page))
                and seen.source(page) is None
                and seen.may_try("open_page", url=address)
            ]
            if unread:
                return _calls(seen, "open_page", [{"url": address} for address in unread])
        return None

    return step


def _cites(*findings: Finding) -> Step:
    def step(seen: Seen) -> Reply | None:
        due = [
            {
                "statement": finding.statement,
                "kind": "finding",
                "quotes": [{"source": source, "quote": quote} for quote in finding.quotes],
            }
            for finding in findings
            if (source := seen.source(finding.page))
            and not seen.marker(finding.statement)
            and seen.may_try("cite", statement=finding.statement)
        ]
        return _calls(seen, "cite", due) if due else None

    return step


def _records_the_disagreement(seen: Seen) -> Reply | None:
    city, auditor = seen.source(story.PROGRAMME), seen.source(story.AUDIT)
    claims = [seen.claim_number(story.CITY_COUNT), seen.claim_number(story.AUDIT_COUNT)]
    if not (city and auditor and all(claims)) or seen.results("record_conflict"):
        return None
    if not seen.may_try("record_conflict"):
        return None
    return use(
        seen.request,
        "record_conflict",
        summary=story.CONFLICT,
        positions=[
            {
                "value": f"{story.COUNTS[0]} electric buses in service",
                "source": city,
                "note": "The city's own page. It does not say what counts as in service.",
            },
            {
                "value": f"{story.COUNTS[1]} electric buses in passenger service",
                "source": auditor,
                "note": "The auditor, who counts buses that carried passengers in September.",
            },
        ],
        effect=story.CONFLICT_EFFECT,
        claims=claims,
        resolution="Both are given. The auditor's count leads, because it says what it counts.",
    )


def _works_out_the_difference(seen: Seen) -> Reply | None:
    claims = [seen.claim_number(story.CITY_COUNT), seen.claim_number(story.AUDIT_COUNT)]
    if not all(claims) or seen.marker(story.DIFFERENCE):
        return None
    ran = seen.results("run_code", purpose=_DIFFERENCE_PURPOSE)
    if not ran and seen.may_try("run_code", purpose=_DIFFERENCE_PURPOSE):
        return use(seen.request, "run_code", code=writing.CALCULATION, purpose=_DIFFERENCE_PURPOSE)
    if not seen.may_try("cite", statement=story.DIFFERENCE):
        return None
    return use(
        seen.request,
        "cite",
        statement=story.DIFFERENCE,
        kind="calculation",
        follows_from=[f"c{number}" for number in claims],
        working=story.DIFFERENCE_WORKING,
    )


# --- making the files ---------------------------------------------------------------------------


def _builds_the_workbook(seen: Seen) -> Reply | None:
    program = writing.workbook_program(seen)
    if not program or seen.results("register_file", path=story.WORKBOOK):
        return None
    built = seen.results("run_code", purpose=_WORKBOOK_PURPOSE)
    if not any(story.WORKBOOK in run.text for run in built):
        if not seen.may_try("run_code", purpose=_WORKBOOK_PURPOSE):
            return None
        return use(seen.request, "run_code", code=program, purpose=_WORKBOOK_PURPOSE)
    if not seen.may_try("register_file", path=story.WORKBOOK):
        return None
    return use(seen.request, "register_file", path=story.WORKBOOK)


def _writes(filename: str, text: Callable[[Seen], str]) -> Step:
    def step(seen: Seen) -> Reply | None:
        if seen.results("write_deliverable", filename=filename):
            return None
        if not seen.may_try("write_deliverable", filename=filename):
            return None
        return use(seen.request, "write_deliverable", filename=filename, text=text(seen))

    return step


def _reads_it_through(seen: Seen) -> Reply | None:
    if seen.results("read_file") or not seen.may_try("read_file", name=story.BRIEFING):
        return None
    return use(seen.request, "read_file", name=story.BRIEFING)


def _hands_in_first(seen: Seen) -> Reply | None:
    if seen.results("submit") or not seen.may_try("submit"):
        return None
    open_points = ["Open: whether the timetable holds depends on charging at Harrow Lane."]
    if not _is_direct(seen) and seen.request.tool("propose_email") is None:
        open_points.append(writing.NO_EMAIL)
    return use(seen.request, "submit", report=" ".join(open_points))


# --- after the checks ---------------------------------------------------------------------------


def _finishes_what_a_check_found(seen: Seen) -> Reply | None:
    """The first draft leaves one line unfinished. When a check quotes it back, it is written."""
    marked_unfinished = story.UNFINISHED.partition(":")[0]
    if marked_unfinished not in seen.told_since_handing_in:
        return None
    if seen.results("edit_deliverable", passage=story.UNFINISHED):
        return None
    if reply := _looks_up(story.COURIER)(seen) or _cites(story.CAUSES)(seen):
        return reply
    if not seen.may_try("edit_deliverable", passage=story.UNFINISHED):
        return None
    return use(
        seen.request,
        "edit_deliverable",
        filename=story.BRIEFING,
        passage=story.UNFINISHED,
        replacement=writing.repaired_line(seen),
        note="Says where the extra cost comes from.",
    )


def _prepares_the_email(seen: Seen) -> Reply | None:
    """Once the checks have had their say, so that what is sent is the corrected briefing."""
    if not seen.results("submit") or seen.results("propose_email"):
        return None
    if not seen.results("write_deliverable", filename=story.BRIEFING):
        return None
    if not seen.receiver or not seen.may_try("propose_email"):
        return None
    return use(
        seen.request,
        "propose_email",
        to=[seen.receiver],
        subject=writing.EMAIL_SUBJECT,
        body=writing.EMAIL_BODY,
        attachments=[{"filename": seen.stored_name(story.BRIEFING)}],
        reason="The briefing is for this address, as the question about the email settled.",
    )


def _hands_in_again(seen: Seen) -> Reply | None:
    """The engine asks again after a repair, a decision or an answer; nothing is left to do."""
    if not seen.request.tool("submit") or not seen.request.free_to_call:
        return None
    return use(seen.request, "submit")


def _calls(seen: Seen, tool: str, arguments: Sequence[dict[str, Any]]) -> Reply:
    """All of them at once where the engine allows that, and otherwise the first."""
    wanted = arguments if seen.request.parallel_calls else arguments[:1]
    return Reply(calls=tuple(call(seen.request, tool, **each) for each in wanted))


_SUBSTANTIAL: tuple[Step, ...] = (
    _says_what_it_is,
    _looks_up(*story.PAGES),
    _cites(*story.FIRST_FINDINGS),
    _records_the_disagreement,
    _works_out_the_difference,
    _builds_the_workbook,
    _writes(story.BRIEFING, writing.briefing),
    _reads_it_through,
    _hands_in_first,
    _finishes_what_a_check_found,
    _prepares_the_email,
    _hands_in_again,
)
_DIRECT: tuple[Step, ...] = (
    _says_what_it_is_not,
    _looks_up(story.PROGRAMME, story.AUDIT),
    _cites(story.CITY_COUNT, story.AUDIT_COUNT, story.DEFINITION),
    _writes(story.ANSWER, writing.direct_answer),
    _hands_in_first,
    _hands_in_again,
)
