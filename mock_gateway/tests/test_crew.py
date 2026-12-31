"""The model that shares its reading out, by its parts. Dobby's own `tests/engine/test_crew.py`
runs whole jobs with assistants."""

import json

from conftest import SEARCH, Client, chat_tool

TOOLS = [chat_tool("search_web", SEARCH), chat_tool("submit", {"type": "object", "properties": {}})]


def test_a_word_about_one_part_changes_the_work_on_that_part_alone(client: Client) -> None:
    word = "For the depots, use the audit report instead."
    for part, query in (("the depots", word), ("the fleet", "the fleet")):
        told = (
            f"Find out about {part}, with a source.\n\n"
            f"While you worked, a person said this to everybody at work on this job.\nAnn: {word}\n"
        )
        body = {"model": "mock/crew", "messages": [{"role": "user", "content": told}]}
        [asked] = client.chat(body | {"tools": TOOLS}).json()["choices"][0]["message"]["tool_calls"]
        assert json.loads(asked["function"]["arguments"])["query"] == query
