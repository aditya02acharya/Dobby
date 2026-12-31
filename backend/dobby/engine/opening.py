"""Writing what an agent starts from after a cut. Pure functions."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from dobby.core.tokens import message_tokens, shorten
from dobby.prompts.files import shipped
from dobby.prompts.registry import Prompts

from .agreement import WORK, Part
from .stand_of_work import Known, fitted
from .view import Message, Stored, is_open

type Render = Callable[[Mapping[str, str]], str]


def writer(prompts: Prompts, model: str) -> Render:
    return lambda values: prompts.render("opening", model=model, **values).text


def opening_text(parts: Sequence[Part], said: Mapping[str, str], render: Render) -> str:
    values = dict.fromkeys(shipped()["opening"].inputs, "") | dict(said)
    for part in parts:
        before = values[part.section]
        between = "\n\n" if part.section in ("kept", "reports", "files") else "\n"
        values[part.section] = f"{before}{between}{part.text}" if before else part.text
    return render(values)


def shared(known: Sequence[Known], tokens: int) -> list[Part]:
    """What the short ones spare, the long ones get. What the checks found comes before the rest."""
    parts = []
    waiting = [each for each in known if each.lines]
    for each in [each for each in waiting if each.section == "gaps"]:
        parts.append(_part(each, tokens))
        tokens -= parts[-1].tokens
        waiting.remove(each)
    waiting.sort(key=lambda each: each.tokens)
    for position, each in enumerate(waiting):
        part = _part(each, max(0, tokens) // (len(waiting) - position))
        tokens -= part.tokens
        parts.append(part)
    return parts


def _part(known: Known, tokens: int) -> Part:
    return Part(known.section, fitted(known, tokens), known.reopen, known.section, group=WORK)


def without_repeats(known: Sequence[Known], newest: Sequence[Stored]) -> list[Known]:
    """What the checks found is often told in the very message that is not answered yet."""
    told = " ".join(str(each.raw.get("content")) for each in newest if not each.is_turn)
    said = " ".join(told.split())
    return [
        replace(each, lines=[line for line in each.lines if line.partition(": ")[2] not in said])
        if each.section == "gaps" and said
        else each
        for each in known
    ]


def squeezed(parts: Sequence[Part], tokens: int) -> list[Part]:
    """Each cut to the same share of what it would like."""
    wanted = sum(part.tokens for part in parts)
    if wanted <= tokens:
        return list(parts)
    share = max(0, tokens) / wanted
    return [replace(part, text=_cut(part.text, int(part.tokens * share))) for part in parts]


def _cut(text: str, tokens: int) -> str:
    kept = shorten(text, tokens, "\n[There is more.]")
    return f"{kept}\n</outside>" if is_open(kept) else kept


def opening_message(text: str) -> Message:
    return {"role": "user", "content": text}


def opening_tokens(text: str) -> int:
    return message_tokens(opening_message(text))
