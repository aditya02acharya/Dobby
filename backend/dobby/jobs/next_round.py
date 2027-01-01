"""The instruction that opens a round after somebody decided about the result."""

from collections.abc import Sequence

from dobby.checks.decided import instruction_of, waits_for_a_round
from dobby.contract import Act, Ask, Digest, EndedBy
from dobby.core.errors import Invalid
from dobby.sources.said import PUT_TOGETHER
from dobby.store.tables import AskAnswerRow

_LONGEST = 18_000  # characters; an instruction can have 20,000
_REST = "And whatever else the checks found."


def instruction(digest: Digest, rows: Sequence[AskAnswerRow], ended_by: EndedBy) -> str:
    """`rows` are all answers of the round. What a check wrote is told apart from what a person
    decided: it may hold words of a source, and only a person gives orders."""
    answered = {each.ask_id for each in rows}
    decided = [instruction_of(each) for each in rows if waits_for_a_round(each)]
    undecided = [each.text for each in digest.asks if each.id not in answered and not _starts(each)]
    to_do = list(dict.fromkeys(each.does for each in digest.still_to_do))
    if not decided and not to_do and ended_by != EndedBy.DEADLINE:
        raise Invalid("Nothing is decided yet. Answer a question first.")
    parts = [
        PUT_TOGETHER,
        _list("Decided:", decided),
        _list("Nobody has decided this yet, so leave it as it is:", undecided),
    ]
    said = "\n\n".join(filter(None, parts))
    if len(said) > _LONGEST:
        raise Invalid("This is too long for one round. Hand the longest answer over as a file.")
    found = _list("Still to do, as the checks have it:", _that_fit(to_do, _LONGEST - len(said)))
    return "\n\n".join(filter(None, (said, found)))


def _starts(asked: Ask) -> bool:
    """Whether to go on answers it, as they do now."""
    return any(each.act == Act.GO_ON for each in asked.answers)


def _list(head: str, entries: Sequence[str]) -> str:
    return "\n".join([head, *(f"- {each}" for each in entries)]) if entries else ""


def _that_fit(entries: Sequence[str], room: int) -> list[str]:
    fit = []
    for each in entries:
        room -= len(each) + 3
        if room < 0:
            return [*fit, _REST]
        fit.append(each)
    return fit
