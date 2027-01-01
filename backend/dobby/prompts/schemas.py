"""What each structured prompt answers.

Small models fill these too, so they stay shallow: short lists of flat objects, few choices, and
the reasoning before the verdict it leads to. Code checks everything here that code can check, for
example that a quoted passage really occurs in the source.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dobby.contract import (
    Effect,
    JobMode,
    KeptAbout,
    MaterialUse,
    Used,
    WantedKind,
)


class Answer(BaseModel):
    """Base of every structured answer. Extra fields are dropped, not an error."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


# --- triage -----------------------------------------------------------------------------------

LimitField = Literal[
    "budget_usd",
    "deadline_at",
    "working_minutes",
    "source_mode",
    "as_of",
    "freshness_days",
    "allowed_domains",
    "blocked_domains",
    "forbid",
]


class StatedLimit(Answer):
    """A limit the person wrote down. `jobs.stated_limits` checks it and gives it its type."""

    field: LimitField = Field(description="Which limit.")
    value: str = Field(
        description="budget_usd: a number. deadline_at, as_of: ISO 8601. working_minutes, "
        "freshness_days: a whole number. source_mode: supplied_only. allowed_domains, "
        "blocked_domains: host names separated by commas. forbid: change, share, publish or spend, "
        "separated by commas."
    )
    words: str = Field(description="The words of the request that set this limit, copied exactly.")


class WantedDeliverable(Answer):
    kind: WantedKind = Field(
        description="What it is, not what it looks like. answer: what answers a question, and "
        "whenever you are unsure. document: a report, memo, letter or plan. slides. "
        "spreadsheet: includes models and forecasts. analysis: conclusions from data. "
        "software: includes scripts and sites. process: something done in another system or sent "
        "to somebody. design: images, layouts. experiment: includes simulations. monitoring: "
        "watching for a change."
    )
    used: Used = Field(
        default=Used.HERE,
        description="Where it will be used. here: read, looked at or tried out on a screen. "
        "paper: printed. elsewhere: in another program, which needs its file.",
    )
    title: str = Field(description="What the person would call it.")
    changes: str = Field(
        default="", description="Letter of the file that it is a changed copy of, if any."
    )
    repairs: bool = Field(
        default=False, description="True when something in that file is broken and has to work."
    )
    look: str = Field(default="", description="Letter of the file whose look it takes, if any.")
    covers: list[str] = Field(
        default=[],
        description="Letters of the files it has to deal with completely, as a summary, a review "
        "or a comparison does.",
    )


class WantedClause(Answer):
    text: str = Field(description="One requirement that can be checked as met or not met.")
    words: str = Field(
        description="The words of the request that say it, copied exactly and in one piece. With "
        "a word such as not or never if one belongs to them."
    )
    how_checked: str = Field(description="How somebody could check it by looking at the result.")


class OpenPoint(Answer):
    """Something the request leaves open. What it assumes is a line of the brief, too."""

    question: str = Field(description="One question, answerable in a few words.")
    assumption: str = Field(
        default="",
        description="What the work goes on with, worded as a requirement. Empty when no guess is "
        "sensible, or when the person asked to see something first.",
    )
    why: str = Field(
        description="What the guess rests on, and what would come out differently if it is wrong."
    )
    changes: Effect = Field(
        description="What a wrong guess would change. recipient: who gets it. cost: what it costs "
        "outside. result: what the result says or does. little: only its form."
    )
    options: list[str] = Field(
        default=[],
        description="The other likely answers, at most three, or empty. Never what is assumed: the "
        "person is offered that by itself.",
    )


class SuggestedUse(Answer):
    letter: str = Field(description="Letter of the file.")
    use: MaterialUse = Field(
        description="facts: statements may be taken from it. change: the result is a changed copy "
        "of it. look: only its colours, letters and layouts. follow: the result is judged by its "
        "rules, once the person says so. background: to be known and not quoted."
    )
    words: str = Field(
        default="",
        description="The words of the request that say so and name the file, copied exactly. "
        "Empty when nobody said it.",
    )


class Triage(Answer):
    mode: JobMode = Field(
        description="direct: one short answer settles it. substantial: anything else."
    )
    title: str = Field(description="At most eight words naming the result.")
    purpose: str = Field(default="", description="What the result is for. Empty for direct.")
    audience: str = Field(default="", description="Who will read or use it. Empty for direct.")
    success: str = Field(
        default="", description="One sentence: what makes the person satisfied. Empty for direct."
    )
    deliverables: list[WantedDeliverable] = Field(description="Only what was asked for.")
    clauses: list[WantedClause] = Field(default=[], description="Empty for direct.")
    limits: list[StatedLimit] = Field(default=[], description="Only limits the request states.")
    open_points: list[OpenPoint] = Field(
        default=[], description="At most eight; often none. The weightiest first."
    )
    uses: list[SuggestedUse] = Field(
        default=[], description="Only for files whose use is not chosen and seems to be another."
    )
    kept: list[int] = Field(
        default=[], description="Numbers of the kept sentences that fit this request."
    )
    chooses: bool = Field(
        default=False,
        description="True when the person has to pick one of several and wants them compared, or "
        "one recommended: a supplier, a flat, a tool. False for a comparison of years or figures.",
    )


# --- instructions -----------------------------------------------------------------------------


class ReadLine(Answer):
    words: str = Field(description="Copied exactly from the instruction, in one piece.")
    line: int = Field(
        default=0, description="Number of the line these words change. 0: a new requirement."
    )
    text: str = Field(
        description="New requirement: the requirement. Changed line: how the whole line could "
        "read now."
    )
    how_checked: str = Field(
        default="", description="How somebody could check it by looking at the result."
    )


class Amendment(Answer):
    """What an instruction adds to a brief. Code decides what becomes of it: nothing in here can
    remove a line or change its words."""

    lines: list[ReadLine] = Field(default=[], description="At most six. Empty when nothing new.")
    limits: list[str] = Field(
        default=[],
        description="Words that set a limit on money, time, sources or what may be done outside, "
        "copied exactly.",
    )
    substantial: bool = Field(
        default=False, description="True when a short answer has become a piece of work."
    )
    chooses: bool = Field(
        default=False,
        description="True when the instruction asks to compare or recommend things the person has "
        "to pick one of.",
    )
    deliverables: list[WantedDeliverable] = Field(
        default=[], description="The files asked for. Only when substantial is true."
    )


# --- reviews ----------------------------------------------------------------------------------


class SupportJudgement(Answer):
    """`verdict` uses the values of `contract.Support` that a reviewer may give."""

    missing: str = Field(
        description="What the claim says that the passage does not, in a few words, or empty."
    )
    verdict: Literal["supported", "partial", "overstated", "insufficient", "contradicted"]
    narrower: str = Field(
        default="",
        description="The claim reworded so that the passage fully supports it. Empty if supported "
        "or if nothing is left.",
    )


class Challenge(Answer):
    claim: int = Field(description="Number of the claim.")
    quote: str = Field(description="The words of the source that challenge it, copied exactly.")
    says: str = Field(default="", description="What the source has instead, in a few words.")
    kind: Literal["contradicts", "qualifies", "other_question"] = Field(
        description="contradicts: both cannot be true. qualifies: the claim needs a condition, "
        "an exception or a doubt that it leaves out. other_question: both are true, each for its "
        "own date, definition or scope."
    )
    why: str = Field(description="One sentence that names what differs.")


class Challenges(Answer):
    challenges: list[Challenge] = Field(description="Empty when the source challenges nothing.")


class Pictured(Answer):
    """A place that no words of the content name."""

    picture: int = Field(
        default=0, description="Number of the attached picture that shows it. 0: the words do."
    )
    part: str = Field(default="", description="What in that picture, in a few words.")


class ClauseJudgement(Pictured):
    seen: str = Field(
        description="One plain sentence on what in the deliverable decides it, quoted or counted, "
        'for a person who has not read your instructions: "It has four pages."'
    )
    quote: str = Field(
        default="",
        description="Words copied exactly from the content that show it: where the requirement is "
        "met, or where it is broken. Code looks them up. Empty only when what is asked for is "
        "absent, when only a picture shows it, or for cannot_tell.",
    )
    other_reading: str = Field(
        default="",
        description="The other fair reading of the requirement, if the verdict would be another "
        "with it. Else empty.",
    )
    verdict: Literal["met", "not_met", "cannot_tell"]
    missing: str = Field(default="", description="What would make it met. Empty when it is met.")


class Problem(Pictured):
    where: str = Field(
        description="Words copied from the deliverable, or the page or cell. Empty when only a "
        "picture shows it."
    )
    problem: str = Field(description="What is wrong there and why it matters to the reader.")
    fix: str = Field(description="The smallest change that puts it right.")
    must_fix: bool = Field(
        description="True when the reader would be misled, or a line of the brief is broken."
    )


class Review(Answer):
    problems: list[Problem] = Field(description="Worst first, at most eight. Empty if none.")

    @property
    def blocking(self) -> list[Problem]:
        return [problem for problem in self.problems if problem.must_fix]


RESULT_QUESTIONS = range(1, 10)  # those that `result_review` asks


class ResultAnswer(Answer):
    question: int = Field(description="Its number.")
    verdict: Literal["holds", "does_not_hold", "cannot_tell"]
    where: str = Field(
        default="", description="The place, with the words or figure there. Empty when it holds."
    )
    material: str = Field(
        default="",
        description="The sentence of the request or the material that it breaks, copied exactly. "
        "Empty when it holds, or when it is not in the material.",
    )
    why: str = Field(
        default="", description="Who would do what wrong, in one or two sentences. Or empty."
    )
    weight: Literal["stop", "mend", "note", ""] = Field(
        default="", description="Of a fault. Empty when it holds."
    )


class ResultReview(Answer):
    answers: list[ResultAnswer] = Field(
        description="Every question in order, and one entry for each fault."
    )

    @property
    def faults(self) -> list[ResultAnswer]:
        return [each for each in self.answers if each.verdict != "holds" and each.weight]

    @property
    def unweighed(self) -> list[ResultAnswer]:
        """What nobody could tell may have no weight: it is no fault of the work then."""
        return [
            each for each in self.answers if each.verdict == "does_not_hold" and not each.weight
        ]


# One objection again, whose place was not there. Not a docstring: small models copy the
# description of a schema into their answer.
class Placed(Pictured):
    seen: str = Field(description="What the work has at that place, in one sentence.")
    holds: bool = Field(description="True only if the work itself shows that it is so.")
    where: str = Field(
        default="",
        description="Words copied exactly from the content. Empty when only a picture shows it, "
        "or when it does not hold.",
    )


class Recomputation(Answer):
    approach: str = Field(description="How each figure is defined and read from the data.")
    program: str = Field(description="The complete Python program, without a Markdown fence.")


class Interaction(Answer):
    """One step in a browser, as `sandbox.browser_models.Step`."""

    do: Literal[
        "click", "hover", "check", "fill", "select", "press",
        "wait_for", "expect_visible", "expect_hidden", "expect_text", "expect_value", "reload",
    ]  # fmt: skip
    target: str = Field(
        description="Playwright selector of one element on the page. Empty for reload."
    )
    value: str = Field(
        default="",
        description="Text, option or key; for expect_value attribute=value. Empty when none is "
        "needed.",
    )


class Interactions(Answer):
    steps: list[Interaction] = Field(
        description="At most twelve. Every important action is followed by an expectation."
    )


# --- learning ---------------------------------------------------------------------------------


class Suggestion(Answer):
    about: KeptAbout = Field(
        description="result: how this person wants results. method: a way of working."
    )
    text: str = Field(description="One sentence of at most 25 words that is clear in another job.")
    kinds: list[WantedKind] = Field(
        description="The kinds of work it is for. Empty when it is for any."
    )
    evidence: str = Field(description="The words of the record that show it, copied exactly.")
    earlier: str = Field(
        description="The words of an earlier job that show the same, copied exactly. Empty when "
        "the person said that it holds for later work."
    )


class Suggestions(Answer):
    suggestions: list[Suggestion] = Field(description="At most one. Empty for most jobs.")


# --- rules of a file that has to be followed --------------------------------------------------


class FoundRule(Answer):
    text: str = Field(description="The rule in one sentence that is clear without the file.")
    quote: str = Field(description="The words of the file that say it, copied exactly.")


class FoundRules(Answer):
    rules: list[FoundRule] = Field(description="At most 30. Empty for a file without rules.")


class RuleJudgement(Answer):
    rule: int = Field(description="Number of the rule.")
    seen: str = Field(description="What in the work decides it, quoted or counted.")
    verdict: Literal["kept", "broken", "not_concerned", "cannot_tell"]
    quote: str = Field(
        default="",
        description="Words copied exactly from the content: where the rule is kept, or where it "
        "is broken. Empty only when what is asked for is absent, or for the other two verdicts.",
    )


class RulesReview(Answer):
    judgements: list[RuleJudgement] = Field(description="One for each rule, in their order.")


# --- answering the questions of a page without its key ----------------------------------------


class SolvedQuestion(Answer):
    id: str = Field(description="The id of the question.")
    working: str = Field(description="How you came to it, in one to four short sentences.")
    answer: list[str] = Field(
        description="choice: every option that is right, copied exactly. number: one number "
        "without its unit. text: the shortest right answer. Empty when it cannot be settled."
    )


class SolvedQuestions(Answer):
    solved: list[SolvedQuestion] = Field(description="One for each question, in their order.")


# --- digest -----------------------------------------------------------------------------------


class AnswerDraft(Answer):
    label: str = Field(description="A few words, such as: Both, with their dates")
    follows: str = Field(description="What the work is like then. One short sentence.")
    act: Literal["settle", "change", "hand_over", "propose"] = Field(
        description="settle: nothing in the work changes. change: the work changes. hand_over: the "
        "person has to write or hand over something. propose: something that was prepared is put "
        "before them again, to approve."
    )
    does: str = Field(default="", description="What has to be done in the work. Not for settle.")
    says: str = Field(default="", description="The exact words that would then stand in the work.")
    replaces: str = Field(
        default="", description="The words that would go, copied exactly from the work."
    )
    reason: str = Field(
        default="", description="Only for the first, and only if you would choose it: why."
    )
    working: str = Field(
        default="", description="For a new result, the sum behind it, such as: 340 + 25 = 365 euros"
    )


class AskDraft(Answer):
    causes: list[str] = Field(description="The findings that it settles, such as F1.")
    question: str = Field(description="One short question.")
    look_for: str = Field(description="What differs, and what the choice hangs on.")
    where: list[str] = Field(
        description="Words copied exactly from the work: what it is about, and all that an answer "
        "would change."
    )
    answers: list[AnswerDraft] = Field(description="Two or three, or none.")
    only_they_have_it: bool = Field(
        default=False, description="Only the person has what is missing. Then without answers."
    )


class CorrectionDraft(Answer):
    causes: list[str] = Field(description="The findings that it puts right, such as F2.")
    names: list[str] = Field(description="What is wrong, a few words for each place.")
    does: str = Field(description="What has to be done. One sentence.")
    note: str = Field(description="What is right, and why.")
    where: list[str] = Field(
        description="Words copied exactly from the work, in the order of the names."
    )


class LookDraft(Answer):
    where: str = Field(description="Words copied exactly from the work.")
    head: str = Field(description="A few words.")
    short: str = Field(default="", description="What it means for them. One short sentence.")
    note: str = Field(default="", description="What they need to know beside it.")
    by: str = Field(
        default="", description="The day by which they have to do something: 2031-09-30"
    )
    working: str = Field(default="", description="For a new result, the sum behind it.")


class DigestAnswer(Answer):
    asks: list[AskDraft]
    corrections: list[CorrectionDraft]
    looks: list[LookDraft]
    holds: str = Field(default="", description="What stays true whatever is decided, or empty.")
    rests_on: str = Field(
        default="", description="The words of the work that say so, copied exactly."
    )
