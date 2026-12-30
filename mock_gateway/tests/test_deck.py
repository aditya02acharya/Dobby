"""The model that makes slides, by its parts. Dobby's own `tests/engine/test_looks.py` runs it in a
whole job."""

from typing import Any

from conftest import Client
from test_demo import LIST, TEXT, form

TOLD = """<request>
Make eight slides from A in the look of B.
</request>

Files that came with it:
<files>
A facts.txt, facts, 9 lines.
B brand.pptx, look (chosen), 1 slide.
</files>"""


def test_slides_are_promised_the_look_and_cover_the_facts(client: Client) -> None:
    shape: dict[str, Any] = dict(mode=TEXT, deliverables=LIST, clauses=LIST)
    read = form(client, "mock/deck", TOLD, **shape)
    (deck,) = read["deliverables"]
    assert (deck["kind"], deck["look"], deck["covers"]) == ("slides", "B", ["A"])


def test_it_never_asks_for_what_is_there_for_its_look(client: Client) -> None:
    tools = [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "parameters": {"type": "object", "properties": {"name": {"type": "string"}}},
            },
        }
    ]
    asked = {"model": "mock/deck", "messages": [{"role": "user", "content": TOLD}], "tools": tools}
    (call,) = client.chat(asked).json()["choices"][0]["message"]["tool_calls"]
    assert call["function"]["arguments"] == '{"name": "A"}'
