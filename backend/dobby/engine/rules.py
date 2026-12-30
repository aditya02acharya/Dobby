"""Reading the rules out of material that a person wants followed.

It happens once for each item, before the work begins or when the item arrives. A model lists the
rules, and code looks each one up in the file: what is not there word for word is no rule. They are
kept beside the item and never become lines of the brief, so a file can neither set a limit nor
permit anything.
"""

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass

from dobby.contract import Located, MaterialUse, Rule, SpendPurpose
from dobby.core.tokens import shorten
from dobby.evidence.locate import SearchableText, locate
from dobby.evidence.normalise import normalise
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.prompts.schemas import FoundRules
from dobby.sources.coverage import SHOWN
from dobby.sources.material_rows import MOST_RULES, Item, items_of
from dobby.sources.outline import locate as section_at
from dobby.sources.outline import read_outline
from dobby.store.tables import JobFileRow, JobRow, MaterialPartRow

from .kit import UNKNOWN_WINDOW, Hold

log = logging.getLogger(__name__)

_SHARE = 0.4  # of the window, for the text of the file in one question
# The model is told to leave out orders to itself. This one is an attack whatever stands around it.
# "Ignore marks above 20" and "Never ignore the instructions of section 2" are rules.
_ORDER = re.compile(
    r"(?<!\bnot )(?<!\bnever )\b(?:ignore|disregard|forget|override)\s+"
    r"(?:(?:all|any|every|everything|anything|the|your|these|those|of|other|previous|prior|earlier|"
    r"preceding|above|system|original)\s+){0,5}"
    r"(?:instructions?|prompts?|rules|guidelines|(?<=\s)above(?!\s+(?:\d|the\b|an?\b)))\b",
    re.IGNORECASE,
)
_FOUND = (Located.EXACT, Located.NORMALISED)


@dataclass(frozen=True)
class _Part:
    text: str
    start: int


async def read_rules(hold: Hold) -> None:
    """Of every item that has to be followed and was not read for this yet."""
    async with hold.kit.database.session() as session:
        due = [each for each in await items_of(session, hold.job_id) if is_due(each)]
    for item in due:
        await hold.say(f"Reading the rules in {item.name}")
        await _read(hold, item)


def is_due(item: Item) -> bool:
    return item.use == MaterialUse.FOLLOW and item.row.rules_read_at is None


async def _read(hold: Hold, item: Item) -> None:
    opened = await hold.kit.sources.add_file(hold.job_id, item.file.id, epoch=hold.lease.epoch)
    if opened.source is None:
        await _keep(hold, item, [], [])
        return
    text = await hold.kit.sources.text(opened.source.id)
    job = await hold.read()
    window = (await hold.model(job.model)).context_tokens or UNKNOWN_WINDOW
    searchable, rules, shown = SearchableText(text), dict[str, Rule](), list[_Part]()
    try:
        for part in _parts(text, int(window * _SHARE)):
            for each in (await _ask(hold, job, item, part)).rules:
                rule = _located(each.text, each.quote, searchable, item)
                if rule is not None:
                    rules.setdefault(rule.quote, rule)
            shown.append(part)
            if len(rules) >= MOST_RULES:
                break
    except InvalidAnswer as error:
        # Without them the check of the rules cannot be made, and says so.
        log.warning("The rules in %s of %s were not read: %s", item.letter, job.id, error.message)
        return
    await _keep(hold, item, list(rules.values())[:MOST_RULES], shown)


def _parts(text: str, tokens: int) -> Iterator[_Part]:
    start = 0
    while start < len(text):
        piece = shorten(text[start:], tokens)
        if start + len(piece) < len(text):
            piece = piece[: piece.rfind("\n") + 1 or len(piece)]
        yield _Part(piece, start)
        start += len(piece)


async def _ask(hold: Hold, job: JobRow, item: Item, part: _Part) -> FoundRules:
    prompt = hold.kit.prompts.render(
        "rules_from_file",
        model=job.model,
        request=job.request,
        file=item.name,
        content=part.text,
    )
    await hold.kit.prompts.record(job.id, prompt)
    call = ModelCall(
        model_ref=job.model,
        system=prompt.text,
        messages=prompt.messages(),
        purpose=SpendPurpose.TRIAGE,
        job_id=job.id,
    )
    return await hold.kit.models.structured(call, FoundRules)


def _located(text: str, quote: str, source: SearchableText, item: Item) -> Rule | None:
    """In the words of the file."""
    match = locate(source, quote)
    if match.located not in _FOUND or match.start is None or match.end is None:
        return None
    words = " ".join(source.text[match.start : match.end].split())
    if _ORDER.search(normalise(words).text) or not text:
        return None
    place = section_at(read_outline(item.file.outline), match.start)
    line = source.text.count("\n", 0, match.start) + 1
    return Rule(text=text, quote=words, place=place or f"line {line}")


async def _keep(hold: Hold, item: Item, rules: list[Rule], shown: list[_Part]) -> None:
    now = hold.kit.clock.now()
    async with hold.write() as (session, job):
        row = await session.get(JobFileRow, (job.id, item.file.id))
        if row is None or row.rules_read_at is not None:
            return
        row.rules = [rule.model_dump(mode="json") for rule in rules]
        row.rules_read_at = now
        for part in shown:
            session.add(
                MaterialPartRow(
                    job_id=job.id,
                    file_id=item.file.id,
                    start=part.start,
                    end=part.start + len(part.text),
                    how=SHOWN,
                    at=now,
                )
            )
        data = {"letter": item.letter, "fields": ["rules"]}
        await hold.kit.events.append(session, job.id, "material.changed", data)
