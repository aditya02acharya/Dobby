"""What binds an agent, word for word and each text once. Pure functions.

It is never shortened and never dropped. When it leaves too little room to work, a person decides
what no longer counts, or chooses a model that reads more.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from dobby.contract import Deliverable, EffectiveLimits, StrandRole
from dobby.core.tokens import shorten, text_tokens
from dobby.jobs.instructions import in_view

from . import wording
from .records import Agreed
from .view import is_open

ALWAYS, KEPT, WORK, STEPS = "always", "kept", "work", "steps"  # groups in `CutRow.parts`
_REQUEST_SHARE = 0.2  # of the room; the rest of a longer one is behind `recall`
_PREVIOUS_SHARE = 0.1
_LONGEST_PREVIOUS = 6_000  # tokens
_SAID = ("request", "brief", "rules", "said", "questions")  # sections with people's words


@dataclass(frozen=True)
class Part:
    """Something an agent has in view."""

    section: str  # where the prompt `opening` puts it
    text: str
    ref: str = ""  # what opens it again
    what: str = ""
    why: str = ""  # the agent's reason to keep it
    group: str = ALWAYS

    @cached_property
    def tokens(self) -> int:
        return text_tokens(self.text)

    def as_row(self) -> dict[str, str | int]:
        return {
            "group": self.group,
            "ref": self.ref or self.section,
            "what": self.what,
            "why": self.why,
            "tokens": self.tokens,
        }


def agreement(
    records: Agreed,
    limits: EffectiveLimits,
    room: int,
    *,
    zone: str,
    previous: str = "",
    kept: Sequence[str] = (),
    deliverables: Sequence[Deliverable] = (),
    done: str = "",
) -> list[Part]:
    """`previous`: the result of the last run of standing work. `kept`: lessons of earlier work.
    `deliverables`: with the wording that stays. `done`: what has happened outside, because it
    must not happen a second time."""
    is_lead = records.strand.role == StrandRole.LEAD
    said = in_view(records.commands, records.clauses)
    parts = [
        Part("request", _request(records, int(room * _REQUEST_SHARE)), what="the request"),
        Part("previous", _previous(previous, room), what="what the last run delivered"),
        Part("brief", wording.brief(records.brief, records.clauses, said), what="the brief"),
        Part("limits", wording.limits(limits, zone), what="the limits"),
        Part("rules", wording.rules(records.material), what="rules to follow"),
        *(
            Part("said", wording.in_force(each, records.clauses), f"i{each.number}", each.by)
            for each in said
        ),
        *(Part("said", f"- {each}", what="told while it worked") for each in records.told),
        Part("questions", wording.questions(records.questions, records.clauses), what="points"),
        Part("choices", wording.choices(records.choices), what="choices, and what counts in them"),
        Part("lessons", "\n".join(f"- {each}" for each in kept), what="from earlier work"),
        Part("done", done, "actions", "what was done outside"),
        Part(
            "deliverables",
            wording.deliverables(deliverables) if is_lead else "",
            what="the files, and wording that stays",
        ),
    ]
    return [part for part in parts if part.text]


def _request(records: Agreed, most: int) -> str:
    if records.strand.role != StrandRole.LEAD:
        return f"<assignment>\n{records.strand.assignment}\n</assignment>"
    rest = "\n[Shortened. Call recall with id request for the rest.]"
    return f"<request>\n{shorten(records.job.request, most, rest)}\n</request>"


def _previous(text: str, room: int) -> str:
    most = min(_LONGEST_PREVIOUS, int(room * _PREVIOUS_SHARE))
    kept = shorten(text, most, "\n[There is more.]")
    return f"{kept}\n</outside>" if is_open(kept) else kept


def share(parts: Sequence[Part], room: int) -> float:
    """How much of what a model can read at once people's words take."""
    said = sum(part.tokens for part in parts if part.section in _SAID)
    return min(1.0, said / room) if room else 1.0
