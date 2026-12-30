"""What each structured prompt answers.

Small models fill these too, so they stay shallow: short lists of flat objects, few choices, and
the reasoning before the verdict it leads to. Code checks everything here that code can check, for
example that a quoted passage really occurs in the source.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dobby.contract import DeliverableKind, JobMode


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
    """A limit the person wrote down. `prompts.stated_limits` checks it and gives it its type."""

    field: LimitField = Field(description="Which limit.")
    value: str = Field(
        description="budget_usd: a number. deadline_at, as_of: ISO 8601. working_minutes, "
        "freshness_days: a whole number. source_mode: supplied_only. allowed_domains, "
        "blocked_domains: host names separated by commas. forbid: change, share, publish or spend, "
        "separated by commas."
    )
    words: str = Field(description="The words of the request that set this limit, copied exactly.")


class WantedDeliverable(Answer):
    kind: DeliverableKind = Field(
        description="answer: prose that answers a question. document: a report, memo, letter or "
        "plan. slides. spreadsheet: includes models and forecasts. analysis: conclusions from "
        "data. software: includes scripts and sites. process: something done in another system or "
        "sent to somebody. design: images, layouts. experiment: includes simulations. monitoring: "
        "watching for a change. interactive: one web page to learn from or to use, such as a "
        "lesson, a quiz or a calculator."
    )
    title: str = Field(description="What the person would call it.")


class WantedClause(Answer):
    text: str = Field(description="One requirement that can be checked as met or not met.")
    origin: Literal["stated", "assumed"] = Field(
        description="stated: the request says it. assumed: you added it."
    )
    how_checked: str = Field(description="How somebody could check it by looking at the result.")


class OpenQuestion(Answer):
    text: str = Field(description="One question, answerable in a few words.")
    why: str = Field(description="What would come out differently depending on the answer.")
    options: list[str] = Field(default=[], description="Two to four likely answers, or empty.")
    blocking: bool = Field(description="True only when no useful work can start without it.")
    assumption: str = Field(description="What is assumed until it is answered.")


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
    questions: list[OpenQuestion] = Field(default=[], description="At most two; usually none.")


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
    kind: Literal["contradicts", "qualifies"] = Field(
        description="contradicts: both cannot be true. qualifies: the claim needs a condition, "
        "date, definition or exception that it leaves out."
    )
    why: str = Field(description="One sentence that names what differs.")


class Challenges(Answer):
    challenges: list[Challenge] = Field(description="Empty when the source challenges nothing.")


class ClauseJudgement(Answer):
    seen: str = Field(description="What in the deliverable decides it, quoted or counted.")
    quote: str = Field(
        default="",
        description="Words copied exactly from the content that show it: where the requirement is "
        "met, or where it is broken. Code looks them up. Empty only when what is asked for is "
        "absent, or for cannot_tell.",
    )
    verdict: Literal["met", "not_met", "cannot_tell"]
    missing: str = Field(default="", description="What would make it met. Empty when it is met.")


class Problem(Answer):
    where: str = Field(description="Words copied from the deliverable, or the page or cell.")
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


class Recomputation(Answer):
    approach: str = Field(description="How each figure is defined and read from the data.")
    program: str = Field(description="The complete Python program, without a Markdown fence.")


class Interaction(Answer):
    """One step in a browser, as `sandbox.models.Step`."""

    do: Literal[
        "click", "hover", "check", "fill", "select", "press",
        "wait_for", "expect_visible", "expect_hidden", "expect_text",
    ]  # fmt: skip
    target: str = Field(description="Playwright selector of one element on the page.")
    value: str = Field(default="", description="Text, option or key. Empty when none is needed.")


class Interactions(Answer):
    steps: list[Interaction] = Field(
        description="At most twelve. Every important action is followed by an expectation."
    )


# --- long work --------------------------------------------------------------------------------


class Handoff(Answer):
    """What a fresh context starts from, next to the brief, limits and decisions it gets anyway."""

    established: list[str] = Field(
        description="Facts found so far, each with its figures and its source or claim number."
    )
    finished: list[str] = Field(description="Parts of the work that are done, with file names.")
    tried: list[str] = Field(description="What was tried and did not work, and why.")
    remaining: list[str] = Field(description="What is still to do.")
    next_step: str = Field(description="The first thing to do, different from what failed.")


# --- learning ---------------------------------------------------------------------------------


class Lesson(Answer):
    kind: Literal["method", "preference"] = Field(
        description="method: a way of working. preference: how this person wants results."
    )
    text: str = Field(description="One instruction of at most 40 words, usable on other tasks.")
    applies_to: str = Field(
        description="When to use it: kinds of deliverable or subject words, separated by commas."
    )
    evidence: str = Field(description="The words of the record that taught this, copied exactly.")


class Lessons(Answer):
    lessons: list[Lesson] = Field(description="At most two. Empty when nothing was learned.")
