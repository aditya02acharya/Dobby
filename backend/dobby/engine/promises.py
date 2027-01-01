"""What the promised files owe to the material, worked out from the answer of triage.

A model names files by letter and forgets some. Letters that do not exist are ignored, what a
person chose is never overruled, and where only one reading is possible code fills the gap. Pure
functions.
"""

import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from dobby.contract import DeliverableKind, JobMode, MaterialUse, Used, UseOrigin
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.formats import WEB_PAGES
from dobby.evidence.carried import carried_by
from dobby.evidence.guards import negation
from dobby.jobs.stated_limits import ReadLimits
from dobby.prompts.schemas import Triage, WantedDeliverable
from dobby.sources.material_rows import Item

from .first_brief import said_in

_KINDS = {
    DeliverableKind.SLIDES: tuple(DECKS),
    DeliverableKind.DOCUMENT: (*WORD_FILES, ".md", ".txt", ".rtf", ".odt", ".pdf", *WEB_PAGES),
    DeliverableKind.SPREADSHEET: (".xlsx", ".xlsm", ".csv", ".tsv"),
}
_WITH_A_LOOK = frozenset({DeliverableKind.SLIDES, DeliverableKind.DOCUMENT})
# Words that ask to be held to a file. Where they are missing, or in another language, its rules are
# offered: "sum up the marking scheme" names it too.
_ASKS_TO_FOLLOW = re.compile(
    r"\b(?:(?<!\bthe )follow(?:s|ing)?|obey|comply|complies|adhere|abide|conform|stick to|keep to"
    r"|according to|accordance|in line with|respect(?! to)|as (?:set out|laid down|required) in"
    r"|(?:judge|mark|grade|score|rate|assess|check|evaluate|measure)\b.{0,60}\b(?:by|against|with)"
    r"|(?:use|apply)\b.{0,60}\b(?:rules?|scheme|rubric|criteria|standards?)"
    r"|(?:be)?folg(?:e|en|t)|gemäß|laut|nach|entsprechend|beachten?|halte[nt]?|hält|einhalten"
    r"|selon|suis|suiv(?:re|ez|ant)|respecte[rz]?|conformément"
    r"|según|sigue|siga|siguiendo|cumpl(?:e|a|ir)|respetar?|conforme"
    r"|secondo|segui(?:re|ndo)?|rispetta(?:re|ndo)?)\b",
    re.IGNORECASE,
)
_DUE = frozenset({"deadline_at", "budget_usd"})
_OUTSIDE = frozenset({DeliverableKind.PROCESS, DeliverableKind.MONITORING})


@dataclass(frozen=True)
class Promise:
    kind: DeliverableKind
    title: str
    used: Used = Used.HERE
    base: Item | None = None  # it is a changed copy of this
    look: Item | None = None
    repairs: bool = False
    covers: tuple[Item, ...] = ()

    @property
    def filename(self) -> str:
        """A changed copy keeps the name. Otherwise it is made from the title."""
        return self.base.name if self.base else ""


def suggested_uses(found: Triage, items: Sequence[Item]) -> list[tuple[Item, MaterialUse]]:
    """For items whose use nobody has chosen, and only where it would be another one."""
    wanted = {each.letter: each.use for each in found.uses}
    for each in found.deliverables:
        wanted |= {each.look: MaterialUse.LOOK, each.changes: MaterialUse.CHANGE}
    by_letter = {_letter(name): use for name, use in wanted.items()}
    return [
        (item, use)
        for item in items
        if (use := by_letter.get(item.letter))
        and use != item.row.use
        and item.row.use_origin != UseOrigin.CHOSEN
        # A file that is there for its look is read by nobody, so a wrong guess hides its facts.
        and (use != MaterialUse.LOOK or item.file.has_look)
    ]


def is_use_said(
    found: Triage, item: Item, use: MaterialUse, items: Sequence[Item], request: str
) -> bool:
    """Whether the person wrote it, as in "Use B as background". It is no assumption then. Rules
    bind from then on, so there the words have to ask for it."""
    stem = PurePosixPath(item.name).stem
    name = re.compile(rf"\b(?:{item.letter}|(?i:{re.escape(stem)}))\b")  # "a" is also a word
    return any(
        said_in(each.words, request)
        and (len(items) == 1 or name.search(each.words) is not None)
        and (use != MaterialUse.FOLLOW or _asks_to_follow(each.words, request))
        for each in found.uses
        if _letter(each.letter) == item.letter and each.use == use
    )


def _asks_to_follow(words: str, request: str) -> bool:
    """And not to leave the rules alone, also where the "not" was left behind before the words."""
    words, request = " ".join(words.split()).casefold(), request.casefold()
    asks = _ASKS_TO_FOLLOW.search(words) is not None
    return asks and not negation(words) and carried_by(words, words, request)


def is_work(found: Triage, limits: ReadLimits, items: Sequence[Item]) -> bool:
    """Whether "one short answer settles it" cannot be, whatever the model says."""
    return (
        found.mode != JobMode.DIRECT
        or len(found.deliverables) > 1
        or any(each.kind in _OUTSIDE for each in found.deliverables)
        or any(item.use == MaterialUse.CHANGE for item in items)
        or any(field in _DUE for _, field, _ in limits.kept)
    )


def promises(found: Triage, items: Sequence[Item]) -> list[Promise]:
    """`items` have the uses that hold now."""
    wanted = list({(each.kind, each.title): each for each in found.deliverables}.values())
    if not wanted:
        wanted = [WantedDeliverable(kind=_usual_kind(items), title=found.title)]
    made = [_promise(each, items) for each in wanted]
    return _with_forgotten_look(_with_forgotten_base(made, items), items)


def _usual_kind(items: Sequence[Item]) -> DeliverableKind:
    """Where nothing was promised: a changed copy is what its original is."""
    only = _only(items, MaterialUse.CHANGE)
    return min(_kinds_of(only)) if only else DeliverableKind.ANSWER


def _promise(wanted: WantedDeliverable, items: Sequence[Item]) -> Promise:
    base = _of_use(items, wanted.changes, MaterialUse.CHANGE)
    covered = {_letter(each) for each in wanted.covers}
    return Promise(
        wanted.kind,
        wanted.title,
        wanted.used,
        base=base,
        look=_of_use(items, wanted.look, MaterialUse.LOOK),
        repairs=wanted.repairs and base is not None,
        covers=tuple(
            item for item in items if item.letter in covered and item.use != MaterialUse.LOOK
        ),
    )


def _with_forgotten_base(made: list[Promise], items: Sequence[Item]) -> list[Promise]:
    """The only item to be changed belongs to the first file of its kind."""
    only = _only(items, MaterialUse.CHANGE)
    if only is None or any(each.base for each in made):
        return made
    place = _first(made, _kinds_of(only))
    return [replace(each, base=only) if each is place else each for each in made]


def _with_forgotten_look(made: list[Promise], items: Sequence[Item]) -> list[Promise]:
    """The only look belongs to the only slides or document of its kind."""
    only = _only(items, MaterialUse.LOOK)
    if only is None or any(each.look for each in made):
        return made
    fitting = _kinds_of(only) & _WITH_A_LOOK
    if sum(each.kind in fitting for each in made) != 1:
        return made
    place = _first(made, fitting)
    return [replace(each, look=only) if each is place else each for each in made]


def _first(made: Sequence[Promise], kinds: AbstractSet[DeliverableKind]) -> Promise | None:
    return next((each for each in made if each.kind in kinds), None)


def _only(items: Sequence[Item], use: MaterialUse) -> Item | None:
    found = [item for item in items if item.use == use]
    return found[0] if len(found) == 1 else None


def _of_use(items: Sequence[Item], letter: str, use: MaterialUse) -> Item | None:
    wanted = _letter(letter)
    return next((item for item in items if item.letter == wanted and item.use == use), None)


def _kinds_of(item: Item) -> frozenset[DeliverableKind]:
    """The kinds that a changed copy of it, or something in its look, can be."""
    ending = PurePosixPath(item.name).suffix.lower()
    kinds = {kind for kind, endings in _KINDS.items() if ending in endings}
    if not kinds or ending in WEB_PAGES:
        kinds.add(DeliverableKind.SOFTWARE)
    return frozenset(kinds)


def _letter(written: str) -> str:
    """ "B" also where a model writes "b", "B." or "B offer.pdf"."""
    words = written.split()
    return words[0].strip(".,:;()[]\"'").upper() if words else ""
