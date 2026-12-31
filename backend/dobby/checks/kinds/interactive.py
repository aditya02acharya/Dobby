"""Pages for use: that one runs by itself, that its controls answer, and that its key is right."""

import json
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.proved import NO_OTHER_BROWSER, NO_OTHER_MODEL, NO_READER
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, failed, passed
from dobby.checks.visits import carried_out, finished_page, from_disk, outside, problems, visit
from dobby.checks.vouching import without_vouching
from dobby.checks.words import count, listed, quoted
from dobby.contract import CheckMethod, DeliverableKind, SpendPurpose
from dobby.core.errors import DobbyError, Invalid
from dobby.deliverables.content_block import Content, ContentItem, content_of, number_in, own_code
from dobby.gateway.types import ModelCall
from dobby.prompts.schemas import SolvedQuestion, SolvedQuestions
from dobby.sandbox.browser_models import ControlTried, Step
from dobby.sandbox.errors import CouldNotProcess

from .every_file import text_proof

_ASKS = re.compile(r"\bdata-question\b|\.dataset\.question\b")
# How a page that was made in another way marks an answer. "correct" alone also stands in a
# calculator and "Wrong number" in a form, so it counts only as a name or as a message of its own.
_MARKS = re.compile(
    r"\b(?:is|in)_?correct\b|correct[_\s]?(?:answer|option|choice|index)|(?:right|wrong)[_\s]?answer|\bquiz"
    r"|(?<=[\"'`>])[\s✓✔✗✘✅❌]*(?:(?:in)?correct|wrong|richtig|falsch|correcte?|incorrecte?|juste|faux"
    r"|correct[oa]|incorrect[oa]|goed|fout(?!:))\b(?!\s*=|-\w|\s+\w)",
    re.IGNORECASE,
)
_PAGES = frozenset({".html", ".htm"})
_MOST_STEPS = 90  # the sandbox takes a hundred in one visit
_MOST_WRONG = 5  # wrong answers tried for one question
_MOST_WORDINGS = 4  # of a right answer in words, tried for one question
_MOST_ASKED = 30  # questions in one call
_MOST_WORDS = 30_000  # of the page, for the model that solves its questions
_TELLING = 25  # characters; a shorter explanation may stand on the page by chance


class PageChecker(Checker):
    kinds = frozenset({DeliverableKind.INTERACTIVE})
    since = 2


class RunsAlone(PageChecker):
    key = "runs_alone"
    name = "It runs from one file without the internet"
    description = (
        "Opened in Dobby's preview and from disk, on a desktop and a phone, with the internet off."
    )
    closes_when = "it opens in both places without an error and asks for nothing outside the file"
    stage = Stage.SANDBOX

    async def run(self, ctx: CheckContext) -> CheckResult:
        if (ending := suffix(ctx.deliverable.filename)) not in _PAGES:
            words = f"It is a {ending or 'nameless'} file. A page for use is one .html file."
            return failed(words, plain="It is not a page that opens in a browser.")
        try:
            on_disk = await from_disk(ctx)
        except CouldNotProcess as error:  # such as a page that is busy for ever
            return failed(f"It does not open. {error.message}")
        shown = await visit(ctx)
        opened = [("In the preview", shown.visits if shown else []), ("From disk", on_disk.visits)]
        asked = dict.fromkeys(address for _, visits in opened for address in outside(visits))
        found = [f"It asks for {each}, which is not in the file." for each in asked]
        seen: set[str] = set()
        for place, visits in opened:
            here = [each for each in problems(visits) if each not in seen]
            seen.update(here)
            found += [f"{place}, {each[0].lower()}{each[1:]}" for each in here]
        if found:
            return failed(found[0], text_proof("What the browser reported", found))
        sizes = listed(each.viewport.name for each in on_disk.visits)
        return replace(
            passed(f"No error at {sizes} size, in the preview and from disk."),
            shows="It opened from one file with the internet off, on a desktop and a phone.",
            not_tried=(NO_READER, NO_OTHER_BROWSER),
        )


class ControlsRespond(PageChecker):
    key = "controls_respond"
    name = "Its controls work by mouse and keyboard"
    description = "A browser used every button, field and link, by mouse, by touch and by keyboard."
    closes_when = "no control causes an error, and the keyboard reaches each of them"
    stage = Stage.SANDBOX

    def applies(self, subject: Subject) -> bool:
        given = subject.deliverable
        return super().applies(subject) and bool(given) and suffix(given.filename) in _PAGES

    async def run(self, ctx: CheckContext) -> CheckResult:
        result = await visit(ctx)
        tried = [each for seen in result.visits for each in seen.controls] if result else []
        left = {name for seen in result.visits for name in seen.controls_left} if result else set()
        if not tried and not left:
            return passed("There is nothing on it to operate.")
        by_control: dict[tuple[str, str], list[ControlTried]] = {}
        for each in tried:
            by_control.setdefault((each.name, each.selector), []).append(each)
        broken = [_fault(name, uses) for (name, _), uses in by_control.items()]
        if faults := list(dict.fromkeys(filter(None, broken))):
            plain = f"{faults[0].partition(', used by ')[0]} causes an error when it is used."
            return failed(faults[0], text_proof("What went wrong", faults), plain=plain)
        idle = [name for (name, _), uses in by_control.items() if not any(u.changed for u in uses)]
        by_mouse = [
            name
            for (name, _), uses in by_control.items()
            if name not in idle and not all(u.changed for u in uses if u.by == "keyboard")
        ]
        never = sorted(left - {name for name, _ in by_control})
        lines = [f"{name}: {_told(uses)}" for (name, _), uses in by_control.items()]
        lines += [f"{name}: could not be used" for name in never]
        worked = len(by_control) - len(idle)
        return replace(
            passed(
                f"{worked} of {count(len(by_control) + len(never), 'control')} did something, and "
                "none caused an error.",
                text_proof("What each one did", lines),
            ),
            shows=f"{count(worked, 'control')} answered to the mouse, to touch and to the keyboard."
            if worked and not by_mouse
            else "",
            not_tried=[
                sentence
                for names, sentence in (
                    (idle, "Pressing {} had no effect that a browser can tell."),
                    (by_mouse, "{} answered to the mouse, and nothing changed with the keyboard."),
                    (never, "{} could not be used in any state that was tried."),
                )
                if names
                for sentence in [sentence.format(listed(map(quoted, dict.fromkeys(names)), most=3))]
            ],
        )


def _fault(name: str, uses: Sequence[ControlTried]) -> str:
    wrong = next((each for each in uses if each.error), None)
    if wrong is None:
        return ""
    return f"{quoted(name, most=80)}, used by {wrong.by}: {wrong.error}"


def _told(uses: Iterable[ControlTried]) -> str:
    said = {each.by: "something changed" if each.changed else "nothing changed" for each in uses}
    return ", ".join(f"by {by} {what}" for by, what in said.items())


# --- the key ------------------------------------------------------------------------------------


@dataclass
class _Try:
    """One step in trying a question."""

    question: ContentItem
    wrong: str  # what it means when it does not come true


@dataclass
class _Visit:
    steps: list[Step] = field(default_factory=list)
    meaning: dict[int, _Try] = field(default_factory=dict)


class AnswersHold(PageChecker):
    key = "answers_hold"
    name = "The answers are right, and the page marks them so"
    description = (
        "A second model answered the questions without the key, and a browser gave the page right "
        "and wrong answers."
    )
    closes_when = "every question is marked as its key says, and a second model agrees with the key"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW

    def applies(self, subject: Subject) -> bool:
        given = subject.deliverable
        return super().applies(subject) and bool(given) and suffix(given.filename) in _PAGES

    async def run(self, ctx: CheckContext) -> CheckResult:
        try:
            page = (await finished_page(ctx)).decode("utf-8", "replace")
            content = content_of(page)
        except Invalid as error:
            return failed(error.message, resolution="the block holds every question and its answer")
        if content is None and (_ASKS.search(page) or _MARKS.search(own_code(page))):
            return failed(
                "It asks questions, and has no block with them and their key, so its answers "
                "could not be checked.",
                resolution="every question and its answer stand in the block that the page draws "
                "itself from",
                plain="Nobody could check the answers to its questions, because the page does not "
                "say in one place which are right.",
                to_do="Try the questions yourself, or tell Dobby to list them with their answers.",
            )
        if content is None:
            unchecked = "Its questions, if it has any, were not checked against a key."
            return replace(passed(unchecked), not_tried=(unchecked,))
        if not content.questions:
            return passed("It asks nothing that has a right answer.")
        words, marked = await _marking(ctx, content)
        try:
            solved = await _solving(ctx, content, words)
        except DobbyError:
            if not marked:
                raise
            solved = _Solving()  # the page has to change in any case
        found = [*marked, *solved.wrong]
        if found:
            plain = solved.plain if solved.wrong and not marked else ""
            result = failed(found[0], text_proof("What is wrong", found), plain=plain)
        else:
            result = _held(ctx, content, solved)
        return replace(
            result, reviewer=ctx.reviewer.model, same_model_review=ctx.reviewer.same_model
        )


def _held(ctx: CheckContext, content: Content, solved: _Solving) -> CheckResult:
    questions = content.questions
    agreed = len(questions) - len(solved.unsettled)
    not_tried = list(solved.unsettled)
    if ctx.reviewer.same_model:
        not_tried.append(NO_OTHER_MODEL)
    if not any(each.claims for each in questions):
        not_tried.append("The answers were not compared with a source: the page names none.")
    agrees = "the key" if agreed == len(questions) else f"{agreed} of them"
    return replace(
        passed(
            f"The page marks right and wrong answers to {count(len(questions), 'question')} as its "
            f"key says. A second reading agrees with {agrees}.",
            *([text_proof("Not settled", solved.unsettled)] if solved.unsettled else []),
        ),
        shows=f"Each of its {len(questions)} questions was answered in the page, rightly and "
        "wrongly, and was marked so."
        if len(questions) > 1
        else "Its question was answered in the page, rightly and wrongly, and was marked so.",
        not_tried=not_tried,
    )


# --- how the page marks -------------------------------------------------------------------------


async def _marking(ctx: CheckContext, content: Content) -> tuple[str, list[str]]:
    """The words on the page as it opens, and how its marking differs from its own key."""
    words, found = "", []
    for index, planned in enumerate(_visits(content.questions)):
        done = (await carried_out(ctx, planned.steps)).steps
        if index == 0 and done:
            words = done[0].text
        wrong: dict[str, str] = {}
        for step in done:
            attempt = planned.meaning.get(step.index)
            if attempt and not step.ok and "Not tried" not in step.error:
                wrong.setdefault(attempt.question.id, attempt.wrong)
        found += wrong.values()
    plain = _plain(words)
    for each in content.questions:
        told = _plain(each.explain)
        if len(told) >= _TELLING and told in plain:
            found.append(f"{_named(each)}: its explanation can be read before it is answered.")
    return words, found


def _visits(questions: Sequence[ContentItem]) -> list[_Visit]:
    """The steps for all questions, in as few visits as the sandbox takes."""
    visits = [_Visit([Step(do="read_text")])]
    for question in questions:
        for steps in _attempts(question):
            if len(visits[-1].steps) + len(steps) > _MOST_STEPS:
                visits.append(_Visit())
            into = visits[-1]
            for step, wrong in steps:
                into.meaning[len(into.steps)] = _Try(question, wrong)
                into.steps.append(step)
    return visits


type _Told = tuple[Step, str]


def _attempts(question: ContentItem) -> list[list[_Told]]:
    """Each begins with a fresh page: how it opens, the right answer, and wrong ones."""
    name, box = _named(question), f'[data-question="{question.id}"]'
    result = f"{box}[data-result], {box} [data-result]"
    open_ = f"{name} is already answered when the page opens."
    opening: list[_Told] = [
        (
            Step(do="expect_value", target=box, value=f"data-question={question.id}"),
            f"{name} is in the list of questions, and nothing on the page is marked "
            f'data-question="{question.id}".',
        ),
        (Step(do="expect_value", target=result, value="data-result="), open_),
        (Step(do="expect_value", target=f"{box} input:checked", value="checked="), open_),
    ]
    if question.kind != "choice":  # a slider always stands somewhere
        empty = f"{box} :is(input:not([type=range]), textarea)"
        opening.append((Step(do="expect_value", target=empty, value="value="), open_))
    right, wrong = _answers(question)
    given = [*((answer, "right") for answer in right), *((answer, "wrong") for answer in wrong)]
    attempts = []
    for index, (answer, verdict) in enumerate(given):
        again = f"{name}: the page did not open once more, so its marking was not tried."
        steps: list[_Told] = [(Step(do="reload"), again), *(opening if index == 0 else [])]
        words = listed(map(quoted, answer))
        for each in answer:
            missing = f"{name}: there is nothing on the page to answer {quoted(each)} with."
            steps.append((_giving(question, box, each), missing))
        # The button of the question, or one for the whole page. Without one, choosing marks.
        button = f"{box} [data-check], [data-check]:not([data-question] *)"
        stuck = f"{name}: after answering {words} its button to check the answer cannot be used."
        steps.append((Step(do="click", target=button, hidden=True), stuck))
        said = "right" if verdict == "right" else "wrong"
        steps.append(
            (
                Step(do="expect_value", target=result, value=f"data-result={verdict}"),
                f"{name}: the key says that {words} is {said}, and the page does not mark it so.",
            )
        )
        attempts.append(steps)
    return attempts


def _giving(question: ContentItem, box: str, answer: str) -> Step:
    if question.kind != "choice":
        return Step(do="fill", target=_field(box), value=answer, hidden=True)
    value = json.dumps(answer, ensure_ascii=False).replace("\\n", "\\a ")
    return Step(do="check", target=f"{box} :is(input, button, option)[value={value}]", hidden=True)


def _field(box: str) -> str:
    return f"{box} :is(input, textarea)"


def _answers(question: ContentItem) -> tuple[list[list[str]], list[list[str]]]:
    """What is right and some of what is wrong, each as what has to be chosen or written."""
    key = question.answer
    if question.kind == "choice":
        others = [each for each in question.options if each not in key]
        # Half of a right answer is not right, and neither is one with something wrong in it.
        wrong = (
            [[each] for each in others]
            if len(key) == 1
            else [key[:1], *([*key, o] for o in others)]
        )
        return [key], wrong[:_MOST_WRONG]
    if question.kind == "number":
        # Whole numbers, and none below zero unless the answer is: a field may refuse the others,
        # and then the page marks nothing.
        value = number_in(key[0]) or 0.0
        away = max(question.tolerance * 3, abs(value) / 2, 1.0)
        above, below = math.ceil(value + away), math.floor(value - away)
        if value >= 0 > below:
            below = math.ceil(value + 2 * away)
        near = round(value + 3 * question.tolerance, _decimals(key[0])[0])  # just too far off
        just_off = [[f"{near:g}"]] if near - value > 2 * question.tolerance > 0 else []
        return [key[:1]], [[str(above)], [str(below)], *just_off]
    return [[each] for each in key[:_MOST_WORDINGS]], [["zzz"]]


def _named(question: ContentItem) -> str:
    return f"Question {question.id}, {quoted(question.ask, most=70)}"


# --- whether the key is right --------------------------------------------------------------------


@dataclass
class _Solving:
    wrong: list[str] = field(default_factory=list)
    unsettled: list[str] = field(default_factory=list)
    plain: str = ""  # the first that is wrong, for a person


async def _solving(ctx: CheckContext, content: Content, words: str) -> _Solving:
    """A question is asked twice before the key counts as wrong, since the solver errs as well."""
    questions, found = content.questions, _Solving()
    first = await _solve(ctx, content, questions, words)
    doubted = [q for q in questions if not agrees(q, first.get(q.id))]
    again = await _solve(ctx, content, doubted, words) if doubted else {}
    for question in doubted:
        one, two = first.get(question.id), again.get(question.id)
        key, name = listed(map(quoted, question.answer)), _named(question)
        if one and two and one.answer and two.answer and _same(question, one.answer, two.answer):
            found.plain = found.plain or (
                f"The page takes {key} for the answer to {quoted(question.ask, most=70)}, and "
                f"worked out twice it is {listed(map(quoted, two.answer))}."
            )
            found.wrong.append(
                f"{name}: the key says {key}. Worked out twice without it, the answer was "
                f"{listed(map(quoted, two.answer))}. {two.working}"
            )
        elif agrees(question, two):
            found.unsettled.append(
                f"{name}: one of two readings came to another answer than {key}."
            )
        else:
            why = next((each.working for each in (two, one) if each and not each.answer), "")
            found.unsettled.append(f"{name}: a second reading could not settle it. {why}".strip())
    return found


async def _solve(
    ctx: CheckContext, content: Content, questions: Sequence[ContentItem], words: str
) -> dict[str, SolvedQuestion]:
    passages, answers = await _passages(ctx, questions), {}
    for start in range(0, len(questions), _MOST_ASKED):
        prompt = ctx.bench.prompts.render(
            "solve_questions",
            model=ctx.reviewer.model,
            audience=content.audience,
            page=without_vouching(words)[:_MOST_WORDS],
            passages=passages,
            questions="\n\n".join(map(asked, questions[start : start + _MOST_ASKED])),
        )
        call = ModelCall(
            model_ref=ctx.reviewer.model,
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.REVIEW,
            job_id=ctx.records.job.id,
        )
        await ctx.bench.prompts.record(ctx.records.job.id, prompt)
        given = await ctx.bench.models.structured(call, SolvedQuestions)
        answers |= {each.id: each for each in given.solved}
    return answers


async def _passages(ctx: CheckContext, questions: Sequence[ContentItem]) -> str:
    """What the sources say where the page names them, so that the page is not its own witness."""
    named = {int(n) for q in questions for each in q.claims for n in re.findall(r"\d+", each)}
    if not named:
        return ""
    claims = await ctx.bench.evidences.of_job(ctx.records.job.id)
    quotes = [e.quote for claim in claims if claim.number in named for e in claim.evidence]
    return "\n\n".join(dict.fromkeys(quotes))[:_MOST_WORDS]


def asked(question: ContentItem) -> str:
    lines = [f"id: {question.id}", f"kind: {question.kind}", f"question: {question.ask}"]
    if question.options:
        lines += ["options:", *[f"- {each}" for each in question.options]]
    if question.unit:
        lines.append(f"unit: {question.unit}")
    return "\n".join(lines)


def agrees(question: ContentItem, solved: SolvedQuestion | None) -> bool:
    if solved is None or not solved.answer:
        return False
    if question.kind == "text":  # any one of the wordings that the key accepts
        return any(_same(question, [each], solved.answer) for each in question.answer)
    return _same(question, question.answer, solved.answer)


def _same(question: ContentItem, one: Sequence[str], other: Sequence[str]) -> bool:
    if question.kind == "number":
        a, b = number_in(one[0]), number_in(other[0])
        return a is not None and b is not None and abs(a - b) <= _slack(question)
    if question.kind == "choice":
        return _chosen(question, one) == _chosen(question, other)
    a, b = _plain(one[0]), _plain(other[0])
    return a == b or f" {a} " in f" {b} " or f" {b} " in f" {a} "


def _chosen(question: ContentItem, answer: Sequence[str]) -> set[str]:
    """The options that are meant. Small slips in copying are fine as long as only one option fits:
    "<" and ">" differ in nothing but a mark, and "Co" and "CO" in nothing but the case."""
    options = [_spaced(each) for each in question.options]
    chosen = set()
    for each in map(_spaced, answer):
        near = [option for option in options if _plain(option) == _plain(each)]
        chosen.add(near[0] if each not in options and len(near) == 1 else each)
    return chosen


def _spaced(words: str) -> str:
    return " ".join(words.split())


def _slack(question: ContentItem) -> float:
    """As far as the key itself is rounded, or as far off as it accepts."""
    decimals, power = _decimals(question.answer[0])
    return max(question.tolerance, 0.5000001 * 10.0 ** (power - decimals) if decimals else 1e-9)


def _decimals(number: str) -> tuple[int, int]:
    """How many digits follow the point, and the power of ten in "6.02e23"."""
    found = re.search(r"[.,](\d+)(?:e([+-]?\d+))?", number, re.IGNORECASE)
    return (len(found[1]), int(found[2] or 0)) if found else (0, 0)


def _plain(words: str) -> str:
    return " ".join(re.sub(r"[^\w%°+−-]+", " ", words.casefold()).split())
