"""Reports, letters and other write-ups: what the reader sees on the page."""

import asyncio
import re
from itertools import pairwise, zip_longest

from dobby.checks.context import CheckContext
from dobby.checks.given import added_words, passed_as_given
from dobby.checks.pages import PageLook, look_at
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, failed, passed
from dobby.checks.words import count, ended, listed, quoted
from dobby.contract import DeliverableKind, Proof
from dobby.deliverables.formats import WITH_PAGES, ending

from .every_file import text_proof

PAGED = frozenset(
    {
        DeliverableKind.DOCUMENT,
        DeliverableKind.SLIDES,
        DeliverableKind.ANALYSIS,
        DeliverableKind.EXPERIMENT,
        DeliverableKind.PROCESS,
        DeliverableKind.MONITORING,
    }
)
WRITTEN = PAGED - {DeliverableKind.SLIDES}
_FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1", re.MULTILINE | re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})[ \t]+(\S.*)$", re.MULTILINE)


def is_markdown(filename: str) -> bool:
    return filename.lower().endswith((".md", ".markdown"))


def has_pages(subject: Subject) -> bool:
    return subject.deliverable is not None and ending(subject.deliverable.filename) in WITH_PAGES


def without_fences(markdown: str) -> str:
    """Without blocks of code, where nothing is a heading, table or link."""
    return _FENCE.sub("", markdown)


def headings(markdown: str) -> list[tuple[int, str]]:
    found = _HEADING.finditer(without_fences(markdown))
    return [(len(each[1]), each[2].rstrip("# \t")) for each in found]


class PagesReadWell(Checker):
    key = "pages_reopened"
    name = "Every page was reopened"
    description = "The finished pages were rendered and none is blank or runs off the paper."
    closes_when = "every page renders, none is blank and nothing is cut off at the edge"
    stage = Stage.SANDBOX
    kinds = PAGED

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and has_pages(subject)

    async def run(self, ctx: CheckContext) -> CheckResult:
        deliverable = ctx.deliverable
        looks = await self._look(ctx)
        blank = [look.number for look in looks if look.blank]
        # Slides may have pictures up to the edge; their layout has a check of its own.
        paper = deliverable.kind != DeliverableKind.SLIDES
        cut = [look.number for look in looks if look.cut_off and paper]
        problems = []
        if blank:
            problems.append(f"{_pages(blank)} blank")
        if cut:
            problems.append(f"{_pages(cut)} cut off at the right-hand edge")
        proofs = [_page_proof(ctx, number) for number in [*blank, *cut][:10]]
        if problems:
            return failed(f"{listed(problems)}.".capitalize(), *proofs)
        said = f"{count(len(looks), 'page')} rendered: none is blank or cut off."
        if paper and (text := await ctx.pages_of_text()) < len(looks):
            # Somebody who asks for two pages does not count the list of sources behind them.
            said += f" The text ends on page {text}, and only source notes follow."
        return passed(said, _page_proof(ctx, 1))

    @staticmethod
    async def _look(ctx: CheckContext) -> list[PageLook]:
        return [
            await asyncio.to_thread(look_at, number, image)
            for number, image in enumerate(await ctx.pages(), start=1)
        ]


def _pages(numbers: list[int]) -> str:
    named = listed((str(number) for number in numbers), most=8)
    return f"page {named} is" if len(numbers) == 1 else f"pages {named} are"


def _page_proof(ctx: CheckContext, number: int) -> Proof:
    return Proof(
        label=f"Page {number}",
        kind="page",
        deliverable_id=ctx.deliverable.id,
        version=ctx.deliverable.current_version,
        page=number,
    )


class HeadingsInOrder(Checker):
    key = "headings_in_order"
    name = "Headings are in order"
    description = "Heading levels do not skip, no heading is repeated by mistake, none is empty."
    closes_when = "heading levels follow each other and every section has content"
    kinds = WRITTEN

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = without_fences(await ctx.text())
        good = f"{count(len(headings(text)), 'heading')} in order."
        if problems := _heading_problems(text):
            given = without_fences(await ctx.bench.changes.words_given(ctx.deliverable))
            new, old = added_words(problems, _heading_problems(given))
            if not new:
                return passed_as_given(good, old)
            return failed(new[0], text_proof("Headings", new))
        if not headings(text):
            return passed("It has no headings, so there is no order to keep.")
        return passed(good)


def _heading_problems(text: str) -> list[str]:
    found = headings(text)
    problems = [
        f"“{after[1]}” jumps from level {before[0]} to level {after[0]}."
        for before, after in pairwise(found)
        if after[0] > before[0] + 1
    ]
    problems += [
        f"The heading {quoted(name)} appears twice in a row."
        for (_, name), (_, following) in pairwise(found)
        if name.casefold() == following.casefold()
    ]
    problems += [ended(f"There is nothing under {quoted(name)}") for name in _empty_sections(text)]
    return problems


def _empty_sections(text: str) -> list[str]:
    """Headings followed directly by another of the same or a higher level, or by the end."""
    marks = list(_HEADING.finditer(text))
    empty = []
    for mark, following in zip_longest(marks, marks[1:]):
        body = text[mark.end() : following.start() if following else len(text)]
        deeper = following is not None and len(following[1]) > len(mark[1])
        if not body.strip() and not deeper:
            empty.append(mark[2].rstrip("# \t"))
    return empty


class TablesAreWhole(Checker):
    key = "tables_are_whole"
    name = "Tables are whole"
    description = "Every row of a table has all its columns, and the header matches them."
    closes_when = "every table row has as many cells as its header"
    kinds = WRITTEN | {DeliverableKind.ANSWER}

    _ROW = re.compile(r"^\s*\|.*\|\s*$")
    _RULE = re.compile(r"^\s*\|(?:\s*:?-+:?\s*\|)+\s*$")

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and _is_markdown_subject(subject)

    async def run(self, ctx: CheckContext) -> CheckResult:
        problems, tables = [], 0
        lines = without_fences(await ctx.text()).splitlines()
        for number, line in enumerate(lines):
            if not self._RULE.match(line) or number == 0 or not self._ROW.match(lines[number - 1]):
                continue
            tables += 1
            width = _cells(line)
            rows = [lines[number - 1]]
            for row in lines[number + 1 :]:
                if not self._ROW.match(row):
                    break
                rows.append(row)
            if len(rows) == 1:
                problems.append(f"The table under {quoted(rows[0].strip(), most=60)} has no rows.")
            problems += [
                f"This row has {_cells(row)} cells where the table has {width}: {row.strip()}"
                for row in rows
                if _cells(row) != width
            ]
        if problems:
            return failed(problems[0], text_proof("Rows", problems))
        return passed(f"{count(tables, 'table')} whole." if tables else "It has no tables.")


def _cells(row: str) -> int:
    return len(re.findall(r"(?<!\\)\|", row.strip())) - 1


def _is_markdown_subject(subject: Subject) -> bool:
    return subject.deliverable is not None and is_markdown(subject.deliverable.filename)
