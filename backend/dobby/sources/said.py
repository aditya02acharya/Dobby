"""What counts as said by a person: only what somebody typed.

That is the request, instructions, answers, decisions about a result, and lines of the brief that a
person wrote or said yes to. A line that a model worded never counts, however well it was read: its
words are in the request anyway. Nor does a sentence that somebody keeps for all jobs. "Our
fleet has 40 buses", kept by a colleague, still needs a source.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from dobby.contract import Ask, ClauseOrigin
from dobby.store.tables import AskAnswerRow, ClauseRow, CommandRow, QuestionRow

# How the instruction begins that Dobby puts together from what was decided about a result. The
# rest of it, after an empty line, are words of models, of checks and of the sources that these
# quote. Somebody can type the same words and go on in the same line: that is theirs.
PUT_TOGETHER = "Go on from the result."


@dataclass(frozen=True)
class Typed:
    text: str
    by: str
    at: datetime


def said_by_people(
    request: str,
    commands: Sequence[CommandRow],
    questions: Sequence[QuestionRow],
    clauses: Sequence[ClauseRow],
    decisions: Sequence[AskAnswerRow],
    *,
    confirmed: bool = True,
) -> list[str]:
    """Each thing by itself, so that figures of one are not read together with words of another.

    Without `confirmed`, words that a person only agreed to are left out: a line they said yes to,
    an answer they picked and the question before it. Dobby put those together and could have put
    something in that nobody should send out.
    """
    said = [request, *(each.text for each in typed(commands, decisions))]
    if confirmed:
        said += [_with_question(each) for each in answered(questions)]
        said += [picked(each) for each in standing(commands, decisions)]
    else:
        # The words of a decision are typed; the answer that it left at a question is more.
        decided = {cover for each in decisions for cover in each.asked["covers"]}
        said += [_typed(e) for e in answered(questions) if f"question:{e.id}" not in decided]
    said += [each.text for each in own_lines(clauses, confirmed=confirmed)]
    return [text for text in said if text.strip()]


def is_put_together(command: CommandRow) -> bool:
    return command.text == PUT_TOGETHER or command.text.startswith(f"{PUT_TOGETHER}\n\n")


def typed(commands: Iterable[CommandRow], decisions: Iterable[AskAnswerRow]) -> list[Typed]:
    """Instructions and decisions in somebody's own words, the oldest first, without what they
    took back."""
    commands = list(commands)
    said = [
        Typed(each.text, each.by, each.at)
        for each in in_force(commands)
        if each.text and not is_put_together(each)
    ]
    said += [Typed(e.words, e.by, e.at) for e in standing(commands, decisions) if e.words]
    return sorted(said, key=lambda each: each.at)


def picked(decision: AskAnswerRow) -> str:
    """The question about a result, and the answer to it that somebody took."""
    asked = Ask.model_validate(decision.asked)
    label = asked.answers[decision.answer].label if decision.answer is not None else ""
    return " ".join(filter(None, (asked.text, label, decision.words)))


def standing(
    commands: Iterable[CommandRow], decisions: Iterable[AskAnswerRow]
) -> list[AskAnswerRow]:
    """Without those that went with an instruction that was taken back."""
    gone = {each.id for each in commands if each.withdrawn_at is not None}
    return [each for each in decisions if each.command_id not in gone]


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
