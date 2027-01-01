"""Checks that every deliverable gets, whatever it is."""

import asyncio
import re
from contextlib import suppress
from urllib.parse import urlsplit

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.given import added, passed_as_given
from dobby.checks.nature import PROGRAMS
from dobby.checks.opening import NothingOpensIt, is_drawn, suffix, trouble
from dobby.checks.pointing import stands_in
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Watch, failed, passed
from dobby.checks.vouching import vouching_lines
from dobby.checks.words import count, ended, listed, quoted
from dobby.contract import Proof
from dobby.core.errors import Invalid
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.formats import OFFICE
from dobby.deliverables.looks.parts import loaded_from_elsewhere
from dobby.deliverables.passages import holds
from dobby.evidence.locate import SearchableText, locate
from dobby.evidence.marks import plain_words, without_markers

_WORD = re.compile(r"\w[^\s]*")
_HEADING = re.compile(r"^\s*(?:#{1,6}\s.*|---+|===+)$")


def text_proof(label: str, lines: list[str], *, most: int = 20) -> Proof:
    shown = lines[:most] + ([f"… and {len(lines) - most} more"] if len(lines) > most else [])
    return Proof(label=label, kind="text", content="\n".join(shown))


class FileOpens(Checker):
    key = "file_opens"
    name = "The file opens"
    description = "The finished file is the kind that was promised, opens, and has content."
    closes_when = "the finished file opens and has content"
    proves_useful = True

    async def run(self, ctx: CheckContext) -> CheckResult:
        deliverable = ctx.deliverable
        version = ctx.records.version(deliverable)
        if version is None:
            return failed(
                f"{deliverable.title} was planned and never written.",
                plain=f"“{deliverable.title}” was not written.",
                to_do="Tell Dobby to write it.",
            )
        data = await ctx.data()
        try:
            problem = await asyncio.to_thread(trouble, deliverable.filename, data, deliverable.kind)
        except NothingOpensIt as error:
            raise CannotCheck(
                f"Nothing here can open {suffix(deliverable.filename) or 'such'} files.",
                resolution="a person has opened the file, or it is delivered in another format",
                to_do="Open the file yourself, and accept it if it is right.",
            ) from error
        if problem:
            return failed(problem)
        if elsewhere := await _loaded_from_elsewhere(ctx, data):
            host = quoted(_host(elsewhere[0]), most=60)
            return failed(
                f"It loads something from {host} when it is opened. "
                "Put the picture or data into the file itself.",
                text_proof("Loaded from", elsewhere),
            )
        if not ctx.subject.has_words:
            return passed(f"{deliverable.filename} opens.")
        lines = without_markers(await ctx.text()).splitlines()
        words = sum(len(_WORD.findall(line)) for line in lines if not _HEADING.match(line))
        is_pdf = suffix(deliverable.filename) == ".pdf"
        if words == 0 and is_pdf and await asyncio.to_thread(is_drawn, data):
            return passed(f"{deliverable.filename} opens, and something is drawn in it.")
        if words == 0:
            return failed("The file has headings at most, and nothing under them.")
        return passed(f"{deliverable.filename} opens and has {count(words, 'word')} in it.")


def _host(address: str) -> str:
    with suppress(ValueError):
        return urlsplit(address.replace("\\", "/")).hostname or address
    return address


async def _loaded_from_elsewhere(ctx: CheckContext, data: bytes) -> list[str]:
    """What the person's own files load as well stays as they had it, and tells nobody more."""
    if suffix(ctx.deliverable.filename) not in OFFICE:
        return []
    found = await asyncio.to_thread(lambda: loaded_from_elsewhere(read_package(data)))
    given = set[str]()
    for item in ctx.records.material if found else ():
        if suffix(item.name) in OFFICE:
            with suppress(Invalid):  # it is damaged, or no such file after all
                theirs = await ctx.bench.blobs.get(item.file.sha256)
                given.update(await asyncio.to_thread(loaded_from_elsewhere, read_package(theirs)))
    return [address for address in found if address not in given]


# Wording that belongs in a draft. Square brackets are allowed where blanks were asked for.
_UNFINISHED = re.compile(
    r"\b(?:TODO|TBD|TBC|FIXME|TKTK|XXX+)\b|\blorem ipsum\b|\bdolor sit amet\b"
    r"|\{\{[^{}\n]*\}\}|\bcontent goes here\b|\byour (?:text|code) here\b",
)
_BLANK = re.compile(
    r"\[(?:insert|your|add|enter|name|date|company|amount|placeholder|describe|fill)\b[^\]\n]{0,80}\]"
    r"|<(?:insert|your|placeholder)[^>\n]{0,80}>",
    re.IGNORECASE,
)
_WANTS_BLANKS = re.compile(
    r"\b(?:template|form|fill[- ]in|placeholder|boilerplate)\b", re.IGNORECASE
)
# What says nothing yet: a note that begins a sentence, to the end of that sentence, and filler. A
# mark in the middle, as in "The rent is TBD", belongs to what is said there.
_SAYS_NOTHING = re.compile(
    r"(?:^|(?<=[.!?]\s))[^\w\n]{0,20}(?:(?:TODO|FIXME)\b|(?:TBD|TBC|TKTK|XXX+):)"
    r"[^\])\n]*?(?:[.!?]+(?=\W|$)|(?=[\])])|$)"
    r"|\{\{[^{}\n]*\}\}|\A\W*[Ll]orem ipsum\b[\s\S]*",
    re.MULTILINE,
)
_BROKEN_MARKER = re.compile(
    r"\[\^(?!c\d+\])[^\]\n]{0,20}\]|\[\^c\d+(?!\d*\])|(?<!\^)\[c\d+\]|\[sources? \d+[\d, ]*\]"
)


def _wants_blanks(records: JobRecords) -> bool:
    wanted = [records.job.request, *(clause.text for clause in records.active_clauses)]
    return any(_WANTS_BLANKS.search(words) for words in wanted)


class NothingUnfinished(Checker):
    key = "nothing_unfinished"
    name = "Nothing left unfinished"
    description = "No placeholders, notes to self or broken citation markers remain in the text."
    closes_when = "every placeholder and broken marker is gone"
    watches = frozenset({Watch.FILE, Watch.CLAIMS})

    def applies(self, subject: Subject) -> bool:
        return subject.has_words

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = await ctx.text()
        patterns = [_UNFINISHED, _BROKEN_MARKER]
        if not _wants_blanks(ctx.records):
            patterns.append(_BLANK)
        found = [match.group() for pattern in patterns for match in pattern.finditer(text)]
        numbers = {claim.number for claim in ctx.records.claims}
        orphans = sorted({int(n) for n in re.findall(r"\[\^c(\d+)\]", text)} - numbers)
        good = "No placeholders or broken markers were found."
        if not found and not orphans:
            return passed(good)
        given = await ctx.bench.changes.words_given(ctx.deliverable)
        before = [match.group() for pattern in patterns for match in pattern.finditer(given)]
        found, old = added(found, before, key=str)
        if not found and not orphans:
            return passed_as_given(good, old)
        unique = list(dict.fromkeys(found))
        said = []
        if unique:
            still = listed(quoted(each, most=60) for each in unique)
            said.append(ended(f"Still in the text: {still}"))
        if orphans:  # whoever reads the page sees the number, and not the notation of the marker
            which = f"statement{'s' if len(orphans) > 1 else ''} {listed(map(str, orphans))}"
            said.append(f"The text cites {which}, and there is nothing behind that.")
        lines = [
            line.strip()
            for line in text.splitlines()
            if any(pattern.search(line) for pattern in patterns)
        ]
        where = (lines or unique) + [f"[^c{number}]" for number in orphans]
        return failed(" ".join(said), text_proof("Where", where))


class DoesNotVouchForItself(Checker):
    key = "does_not_vouch"
    name = "Does not vouch for itself"
    description = (
        "Nothing in the deliverable tells a reviewer what to decide, or claims that it was checked."
    )
    closes_when = "those lines are gone; whether the work is right is shown by the checks"

    async def run(self, ctx: CheckContext) -> CheckResult:
        lines = await asyncio.to_thread(vouching_lines, await self._words(ctx))
        if not lines:
            return passed("Nothing in it speaks to a reviewer.")
        return failed(
            f"{ended(f'It speaks to whoever checks it: {quoted(lines[0])}')} "
            "Reviewers were not shown this.",
            text_proof("Lines", lines),
        )

    @staticmethod
    async def _words(ctx: CheckContext) -> str:
        """What it says to people. A program may well print that all checks passed."""
        ending = suffix(ctx.deliverable.filename)
        if ending in PROGRAMS:
            return ""
        text = await ctx.text()
        return f"{text}\n\n{(await ctx.project()).reading}" if ending == ".zip" else text


class LockedWordingKept(Checker):
    key = "locked_wording"
    name = "Your wording is intact"
    description = "Every passage a person wrote or approved is still there, word for word."
    closes_when = "each of those passages is back exactly as it was"
    watches = frozenset({Watch.FILE, Watch.LOCKS})

    def applies(self, subject: Subject) -> bool:
        wanted = subject.deliverable
        return wanted is not None and any(
            lock.deliverable_id == wanted.id for lock in subject.records.locks
        )

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = await ctx.text()
        locks = [each for each in ctx.records.locks if each.deliverable_id == ctx.deliverable.id]
        lost = [each for each in locks if not each.removed and not holds(text, each.text)]
        back = [each for each in locks if each.removed and holds(text, each.text)]
        if not lost and not back:
            return passed(f"{count(len(locks), 'passage')} kept as you left them.")
        near = [each for each in lost if locate(SearchableText(text), each.text).found]
        said = []
        if lost:
            altered = f" ({len(near)} of them reworded)" if near else ""
            gone = "is" if len(lost) == 1 else "are"
            said.append(f"{count(len(lost), 'passage')} you wrote or approved {gone} gone{altered}")
        if back:
            said.append(f"{count(len(back), 'passage')} you deleted came back")
        return failed(
            ended(f"{'; '.join(said)}: {quoted((lost + back)[0].text)}"),
            text_proof("Passages", [each.text for each in lost + back]),
        )


_FEWEST_WORDS = 5  # less is a heading or a label
# A paragraph, or one item, row or cell: a change in one of them leaves the others where they are.
_PASSAGES = re.compile(
    r"\n\s*\n|(?:^|\n)[ \t]*(?:[-*+]|\d+[.)])[ \t]+|\n(?=[ \t]*\||[^!\n]{1,80}![A-Z]{1,3}\d+: )"
)


def _as_read(passage: str) -> str:
    """The cells of a row without the marks that draw it."""
    if not passage.startswith("|"):
        return passage
    return "; ".join(cell.strip() for cell in passage.strip("| \t\n").split("|"))


def _is_lost(passage: str, now: SearchableText, placeholders: list[re.Pattern[str]]) -> bool:
    """Whether something that it said is gone. A placeholder said nothing, and a sentence in which
    one was filled in is still there."""
    said = [passage]
    for pattern in placeholders:
        said = [part for each in said for part in pattern.split(each)]
    said = [each.strip() for each in said if _WORD.search(each)]
    if sum(len(each.split()) for each in said) < _FEWEST_WORDS:
        return False
    return not all(stands_in(now, each) for each in said)


class NothingCutToPass(Checker):
    """A fact for reviewers and for the person rather than a verdict: cutting can be right."""

    key = "cut_in_repair"
    name = "What repairs removed"
    description = (
        "Lists parts that disappeared after a check had failed, so that no loss is silent."
    )
    closes_when = "the parts that repairs removed are listed"
    disclosed = True

    def applies(self, subject: Subject) -> bool:
        deliverable = subject.deliverable
        if deliverable is None or not subject.has_words:
            return False
        failed_at = subject.records.failed_versions.get(deliverable.id)
        return failed_at is not None and failed_at < deliverable.current_version

    async def run(self, ctx: CheckContext) -> CheckResult:
        deliverable = ctx.deliverable
        before = ctx.records.failed_versions[deliverable.id]
        job_id = ctx.records.job.id
        old = without_markers(await ctx.bench.deliverables.text(job_id, deliverable.id, before))
        new = SearchableText(without_markers(await ctx.text()))
        placeholders = [_SAYS_NOTHING, *([] if _wants_blanks(ctx.records) else [_BLANK])]
        gone = [
            plain_words(_as_read(passage.lstrip("# \n")))
            for passage in _PASSAGES.split(old)
            if _is_lost(passage, new, placeholders)
        ]
        if not gone:
            return passed(f"Nothing was lost of version {before}, which failed a check.")
        return passed(
            f"Since version {before}, which failed a check, {count(len(gone), 'passage')} "
            f"{'was' if len(gone) == 1 else 'were'} cut or rewritten. "
            f"The first of them: {quoted(gone[0], most=100)}",
            text_proof(f"No longer there from version {before}", [quoted(each) for each in gone]),
        )
