"""The model that changes files, by its parts. Dobby's own `tests/engine/test_repairs.py` runs it
in whole jobs."""

from typing import Any

from conftest import Client
from test_demo import LIST, TEXT, form

MODEL = "mock/code"
FILES = """
<files>
A error.txt, facts, 9 lines.
B rates.py, facts, 120 lines of Python.
</files>"""
SHAPE: dict[str, Any] = dict(
    mode=TEXT, deliverables=LIST, uses=LIST, clauses=LIST, open_points=LIST
)


def test_a_program_is_to_be_changed_and_its_trace_is_not(client: Client) -> None:
    told = f"<request>\nRepair it, please.\n</request>\n{FILES}"
    read = form(client, MODEL, told, **SHAPE)
    assert read["uses"] == [{"letter": "B", "use": "change", "words": ""}]
    [wanted] = read["deliverables"]
    assert (wanted["kind"], wanted["changes"], wanted["repairs"]) == ("software", "B", True)


def test_words_to_replace_are_no_repair(client: Client) -> None:
    asked = "<request>\nChange “30 days” to “14 days”.\n</request>"
    told = f"{asked}\n\nA offer.docx, change (chosen), 2 pages."
    [wanted] = form(client, MODEL, told, **SHAPE)["deliverables"]
    assert (wanted["kind"], wanted["changes"], wanted["repairs"]) == ("document", "A", False)
