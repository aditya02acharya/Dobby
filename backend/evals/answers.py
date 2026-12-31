"""Answers that only an evaluation asks for. The product gets the same thing as tool calls."""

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


class SetOut(Answer):
    why: str = Field(description="One sentence: why you use the tool here, or why not.")
    call: WeighOptionsArguments | None = Field(
        description="What you give weigh_options. Null when you would not use it here."
    )
