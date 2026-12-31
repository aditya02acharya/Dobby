"""The model that recommends one of several, by its parts. Dobby's own
`tests/engine/test_choices.py` runs it in a whole job."""

from typing import Any

from conftest import Client
from test_demo import LIST, TEXT, form

MODEL = "mock/choice"


def asks(client: Client, request: str) -> dict[str, Any]:
    told = f"<request>\n{request}\n</request>"
    shape: dict[str, Any] = dict(mode=TEXT, deliverables=LIST, clauses=LIST)
    return form(client, MODEL, told, chooses={"type": "boolean"}, **shape)


def test_a_question_of_which_one_is_a_choice(client: Client) -> None:
    read = asks(client, "The price matters a lot to us. Which supplier should we take?")
    assert read["chooses"] is True
    assert read["clauses"][0]["words"] == "Which supplier should we take?"
    assert asks(client, "Sum up the offers.")["chooses"] is False
