"""Answers that only an evaluation asks for. The product gets the same thing as tool calls."""

from pydantic import Field

from dobby.prompts.schemas import Answer


class NextStep(Answer):
    why: str = Field(description="One sentence: why this is the best next step.")
    tool: str = Field(description="Name of exactly one of the tools.")
    input: str = Field(
        description="The main argument: the words to search, the address, the file, the statement, "
        "the text or the question."
    )


class CorrectedText(Answer):
    text: str = Field(description="The complete corrected text.")
