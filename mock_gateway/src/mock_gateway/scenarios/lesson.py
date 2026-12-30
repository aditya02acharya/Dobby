"""A model that makes a page to learn from: six questions on percentages in one file, tried out and
handed in.

As a reviewer it answers the questions from a list of its own, so a wrong key in the page is found.
"""

import json
import re
from pathlib import Path

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, use
from ..settings import Settings

FILENAME = "Percent at the shop.html"  # as the brief promises it: Dobby keeps that name
_PAGE = Path(__file__).with_name("lesson.html")
QUESTIONS = [
    {
        "id": "q1",
        "kind": "choice",
        "ask": "What does 25 percent mean?",
        "options": ["25 out of 100", "1 out of 25", "25 out of 1,000"],
        "answer": ["25 out of 100"],
        "explain": "Percent is short for “out of a hundred”.",
    },
    {
        "id": "q2",
        "kind": "choice",
        "ask": "Shoes cost $60 and are 50 percent off. What do you pay?",
        "options": ["$10", "$30", "$50"],
        "answer": ["$30"],
        "explain": "50 percent is one half, and half of $60 is $30.",
    },
    {
        "id": "q3",
        "kind": "choice",
        "ask": "Which of these are the same as 50 percent? Choose all.",
        "options": ["one half", "5 out of 10", "one fifth", "5 out of 100"],
        "answer": ["one half", "5 out of 10"],
        "explain": "One half and 5 out of 10 are both 50 out of 100.",
    },
    {
        "id": "q4",
        "kind": "number",
        "ask": "A bag costs $40 and is 15 percent off. How much do you save?",
        "answer": ["6"],
        "unit": "dollars",
        "explain": "10 percent of $40 is $4 and 5 percent is $2. Together they make $6.",
    },
    {
        "id": "q5",
        "kind": "text",
        "ask": "Which sign stands for percent?",
        "answer": ["%", "% sign"],
        "explain": "The sign % stands behind the number, as in 20%.",
    },
    {
        "id": "q6",
        "kind": "choice",
        "ask": "A price goes up by 10 percent and then down by 10 percent. Where does it end?",
        "options": ["Below the first price", "At the first price", "Above the first price"],
        "answer": ["Below the first price"],
        "explain": "The way down starts from a higher price, so 10 percent of it is more.",
    },
]
_ASKED = re.compile(r"(?m)^id: (\S+)$")


def page(questions: list[dict[str, object]] | None = None) -> str:
    """The finished page, for the scenario and for tests that change something in it."""
    content = {
        "dobby": 1,
        "title": "Percent at the shop",
        "for": "Children of ten to twelve",
        "items": QUESTIONS if questions is None else questions,
    }
    block = json.dumps(content, ensure_ascii=False).replace("<", "\\u003c")
    return _PAGE.read_text(encoding="utf-8").replace("{{content}}", block)


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("solved"):
        known = {str(each["id"]): each for each in QUESTIONS}
        solved = [
            {"id": id_, "working": known[id_]["explain"], "answer": known[id_]["answer"]}
            for id_ in _ASKED.findall(request.last_user)
            if id_ in known
        ]
        return answer(request, solved=solved)
    if request.wants("steps"):
        return answer(request, steps=_STEPS)
    if request.wants("verdict", "quote"):
        quote = "Percent means “out of a hundred”."
        return answer(request, verdict="met", seen="The page teaches it.", quote=quote)
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.free_to_call:
        return _work(request)
    return Reply(text="A page with six questions on percentages.")


_STEPS = [
    {"do": "check", "target": 'input[value="$30"]', "value": ""},
    {"do": "click", "target": '[data-question="q2"] [data-check]', "value": ""},
    {
        "do": "expect_value",
        "target": '[data-question="q2"] [data-result]',
        "value": "data-result=right",
    },
    {"do": "reload", "target": "", "value": ""},
    {"do": "check", "target": 'input[value="$10"]', "value": ""},
    {"do": "click", "target": '[data-question="q2"] [data-check]', "value": ""},
    {"do": "expect_text", "target": '[data-question="q2"] [data-result]', "value": "Not yet"},
]


def _read_request(request: ModelRequest) -> Reply:
    return answer(
        request,
        mode="substantial",
        title="A page to learn percentages",
        purpose="Learn what percent means by trying it.",
        audience="Children of ten to twelve",
        success="A child can work out a price with something off.",
        deliverables=[{"kind": "interactive", "title": "Percent at the shop", "covers": []}],
        clauses=[
            {
                "text": "The page teaches percentages with questions to answer.",
                "words": "",
                "how_checked": "Answer the questions in the page.",
            }
        ],
        limits=[],
        uses=[],
        open_points=[],
    )


def _work(request: ModelRequest) -> Reply:
    """Write the page, try it, look at it where that is possible, and hand it in."""
    path = f"deliverables/{FILENAME}"
    if not request.results("write_deliverable"):
        return use(request, "write_deliverable", filename=FILENAME, text=page(), kind="interactive")
    if request.tool("browse_local") and not request.results("browse_local"):
        return use(request, "browse_local", path=path, for_use=True)
    if request.tool("look_at") and not request.results("look_at"):
        return use(request, "look_at", name=FILENAME)
    return use(request, "submit", headline="Six questions on percentages, in one page.")


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/lesson",
            name="Mock: Lesson",
            description="Makes a page with six questions on percentages, tries it and hands it in.",
            respond=respond,
            vision=True,
        )
    ]
