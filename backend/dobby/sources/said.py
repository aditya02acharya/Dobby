"""What counts as said by a person: only what somebody typed.

That is the request, instructions, answers, and lines of the brief that a person wrote or said yes
to. A line that a model worded never counts, however well it was read: its words are in the request
anyway. Nor does a sentence that somebody keeps for all jobs. "Our fleet has 40 buses", kept by a
colleague, still needs a source.
"""

from collections.abc import Iterable, Sequence

from dobby.contract import ClauseOrigin
from dobby.store.tables import ClauseRow, CommandRow, QuestionRow


def said_by_people(
    request: str,
    commands: Sequence[CommandRow],
    questions: Sequence[QuestionRow],
    clauses: Sequence[ClauseRow],
    *,
    confirmed: bool = True,
) -> list[str]:
    """Each thing by itself, so that figures of one are not read together with words of another.

    Without `confirmed`, words that a person only agreed to are left out: a line they said yes to,
    an answer they picked and the question before it. Dobby put those together and could have put
    something in that nobody should send out.
    """
    said = [request, *(each.text for each in in_force(commands))]
    said += [_with_question(each) if confirmed else _typed(each) for each in answered(questions)]
    said += [each.text for each in own_lines(clauses, confirmed=confirmed)]
    return [text for text in said if text.strip()]


def in_force(commands: Iterable[CommandRow]) -> list[CommandRow]:
    """Without what somebody took back."""
    return [each for each in commands if each.withdrawn_at is None]


def answered(questions: Iterable[QuestionRow]) -> list[QuestionRow]:
    """Without those of a round that somebody went back behind."""
    return [each for each in questions if each.answer and each.replaced_by is None]


def own_lines(clauses: Iterable[ClauseRow], *, confirmed: bool = True) -> list[ClauseRow]:
    """Lines whose words are a person's."""
    origins = {ClauseOrigin.WRITTEN, *([ClauseOrigin.CONFIRMED] if confirmed else [])}
    return [each for each in clauses if each.active and each.origin in origins]


def _with_question(question: QuestionRow) -> str:
    """ "Forty" says nothing without "How many buses?"."""
    return f"{question.text} {question.answer}"


def _typed(question: QuestionRow) -> str:
    answer = (question.answer or "").strip()
    offered = {each.strip() for each in (question.assumption, *question.options)}
    return "" if answer in offered else answer
