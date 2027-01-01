"""Answers that only an evaluation asks for. The product gets the same thing as tool calls."""

from typing import Literal

from pydantic import Field

from dobby.prompts.schemas import Answer
from dobby.tools.weighing import WeighOptionsArguments


class NextStep(Answer):
    why: str = Field(description="One sentence: why this is the best next step.")
    tool: str = Field(description="Name of exactly one of the tools.")
    input: str = Field(
        description="The main argument: the words to search, the address, the file, the statement, "
        "the text or the question."
    )


class CorrectedText(Answer):
    text: str = Field(description="The complete corrected text.")


class WorkedFigure(Answer):
    figure: int = Field(description="Number of the figure.")
    value: float | None = Field(description="Null when the data cannot give it.")


class WorkedOut(Answer):
    working: str = Field(description="How each figure is defined and worked out, in short.")
    values: list[WorkedFigure] = Field(description="One for each figure, in their order.")


class ToldLater(Answer):
    moment: int = Field(description="Number of the moment.")
    says: str = Field(
        description="What the result tells them then, as it stands there: the figure or the word "
        "that matters, in at most 12 words."
    )


class ChosenForm(Answer):
    why: str = Field(description="One sentence: where the person is then and what they do with it.")
    form: Literal["words", "page", "sheet", "drawing", "file"] = Field(
        description="words: an answer or a text to read or send. page: something to set, press or "
        "find on a screen. sheet: for paper. drawing: a picture, a plan or a film. file: for "
        "another program."
    )
    first: str = Field(description="What they read first, in at most 40 words.")
    blank: list[str] = Field(
        description="What is empty until the person gives it, each in a few words. Empty when "
        "there is nothing like that."
    )
    later: list[ToldLater] = Field(description="One for each moment that was asked about.")


class SetOut(Answer):
    why: str = Field(description="One sentence: why you use the tool here, or why not.")
    call: WeighOptionsArguments | None = Field(
        description="What you give weigh_options. Null when you would not use it here."
    )
