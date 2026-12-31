"""Pages for use, opened and used in the real sandbox."""

import copy
from collections.abc import Callable
from typing import Any

import pytest
from mock_gateway.scenarios.lesson import QUESTIONS, page

from dobby.checks.kinds.interactive import agrees
from dobby.contract import Check, CheckStatus, DeliverableKind, JobStatus
from dobby.deliverables.content_block import ContentItem
from dobby.prompts.schemas import SolvedQuestion
from dobby.sandbox.browser_models import BrowseRequest, BrowseResult

from .reviewer import ScriptedReviewer
from .world import World

PASSED, FAILED = CheckStatus.PASSED, CheckStatus.FAILED
MINE = ("runs_alone", "controls_respond", "accessible_basics", "answers_hold")


def knows(answers: dict[str, list[str]] | None = None) -> Callable[[str], list[dict[str, Any]]]:
    """A second model that is right, except where told otherwise."""
    right = {str(each["id"]): each["answer"] for each in QUESTIONS} | (answers or {})

    def solve(text: str) -> list[dict[str, Any]]:
        return [
            {"id": key, "working": f"Worked out {key}.", "answer": answer}
            for key, answer in right.items()
            if f"id: {key}\n" in text
        ]

    return solve


@pytest.fixture
def lesson(lab: World, reviewer: ScriptedReviewer) -> Callable[..., Any]:
    async def check(html: str, solve: Any = None) -> dict[str, Check]:
        reviewer.solve = solve or knows()
        reviewer.steps = [
            {"do": "click", "target": "#again", "value": ""},
            {"do": "expect_value", "target": "#off", "value": "value=20"},
        ]
        await lab.job("A page to learn percentages.", clauses=["It teaches percentages"])
        await lab.deliver(html, kind=DeliverableKind.INTERACTIVE, filename="lesson.html")
        return await lab.run()

    return check


def _changed(index: int, **changes: Any) -> list[dict[str, Any]]:
    questions = copy.deepcopy(QUESTIONS)
    questions[index] |= changes
    return questions


async def test_a_lesson_that_works(lesson: Any, reviewer: ScriptedReviewer) -> None:
    checks = await lesson(page())
    for key in (*MINE, "interactions_work"):
        assert checks[key].status == PASSED, (key, checks[key].summary, checks[key].proofs)
    assert "opens_in_browser" not in checks
    assert checks["runs_alone"].shows.startswith("It opened from one file with the internet off")
    assert checks["controls_respond"].shows.endswith("to touch and to the keyboard.")
    assert checks["controls_respond"].not_tried == []
    assert checks["answers_hold"].shows.startswith("Each of its 6 questions")
    assert any("names none" in each for each in checks["answers_hold"].not_tried)
    asked = next(each for each in reviewer.shown if "id: q6" in each)
    assert "starts from a higher price" not in asked  # the explanations are the key as well
    assert "Percent means “out of a hundred”" in asked
    judged = next(each for each in reviewer.shown if "Requirement: It teaches percentages" in each)
    assert "starts from a higher price" in judged  # nobody can judge a page without its questions


OWN_MARKING = """<!DOCTYPE html><html lang="en"><head><title>Percent</title></head><body>
<h1>Percent</h1><p>What is 10% of 50?</p><button onclick="tell(5)">5</button>
<button onclick="tell(10)">10</button><p id="said"></p>
<script>function tell(given) {
document.getElementById('said').textContent = given === 10 ? 'Correct!' : 'Try again'; }</script>
</body></html>"""


@pytest.mark.parametrize("said", ["Correct!", "✓ Correct", "Richtig: 5 ist ein Zehntel", "Juste"])
async def test_a_lesson_that_marks_answers_in_a_way_of_its_own_does_not_pass(
    lesson: Any, said: str
) -> None:
    found = (await lesson(OWN_MARKING.replace("Correct!", said)))["answers_hold"]
    assert found.status == FAILED
    assert "has no block with them and their key" in found.summary


@pytest.mark.parametrize(
    "said", ["Ten: correct to two decimals", "Wrong input: a number is needed", "Fout: geen getal"]
)
async def test_a_page_without_questions_needs_no_key(lesson: Any, said: str) -> None:
    other = OWN_MARKING.replace("Correct!", said)
    found = (await lesson(other))["answers_hold"]
    assert found.status == PASSED
    assert found.summary == "Its questions, if it has any, were not checked against a key."


async def test_a_wrong_key_is_found_by_the_second_model(lesson: Any) -> None:
    checks = await lesson(page(_changed(1, answer=["$50"])))
    found = checks["answers_hold"]
    assert found.status == FAILED
    assert "Question q2" in found.summary
    assert "the key says “$50”" in found.summary
    assert "Worked out q2." in found.summary


async def test_one_other_answer_out_of_two_is_told_and_does_not_fail(lesson: Any) -> None:
    times = iter([["$10"], ["$30"]])

    def wavers(text: str) -> list[dict[str, Any]]:
        return knows({"q2": next(times)} if "id: q2\n" in text else {})(text)

    checks = await lesson(page(), wavers)
    assert checks["answers_hold"].status == PASSED
    assert "one of two readings" in checks["answers_hold"].not_tried[0]


async def test_a_key_that_nobody_else_agrees_with_does_not_pass(lesson: Any, lab: World) -> None:
    ids = [str(each["id"]) for each in QUESTIONS]
    found = (await lesson(page(), knows({key: [] for key in ids[:3]})))["answers_hold"]
    assert found.status == CheckStatus.COULD_NOT_RUN
    assert found.reviewer
    outcome = await lab.gate.preview(lab.job_id)
    assert outcome.status == JobStatus.PARTIAL
    said = "A second reading could not settle 3 of 6 answers."
    assert said in [gap.text for gap in outcome.gaps]


async def test_the_only_answer_unsettled_is_told_in_words_of_ours(lesson: Any, lab: World) -> None:
    found = (await lesson(page(_changed(0)[:1]), knows({"q1": []})))["answers_hold"]
    assert found.status == CheckStatus.COULD_NOT_RUN
    outcome = await lab.gate.preview(lab.job_id)
    assert "A second reading could not settle its answer." in [gap.text for gap in outcome.gaps]
    assert "Worked out q1." in found.proofs[0].content


async def test_several_unsettled_answers_are_told_in_one_sentence(lesson: Any) -> None:
    ids = [str(each["id"]) for each in QUESTIONS]
    found = (await lesson(page(), knows({key: [] for key in ids[:2]})))["answers_hold"]
    assert found.status == PASSED
    assert found.not_tried[0] == "A second reading could not settle 2 of 6 answers."
    assert not any("Question q" in each for each in found.not_tried)
    assert "Question q2" in found.proofs[0].content


async def test_marking_that_differs_from_the_key(lesson: Any) -> None:
    lenient = "return given.length === item.answer.length &&"
    checks = await lesson(page().replace(lenient, "if (item.id === 'q6') return true; " + lenient))
    found = checks["answers_hold"]
    assert found.status == FAILED
    assert "Question q6" in found.summary
    assert "is wrong, and the page does not mark it so" in found.summary


async def test_a_check_button_that_never_works_is_not_a_pass(lesson: Any) -> None:
    dead = page().replace("check.disabled = given().length === 0", "")
    found = (await lesson(dead))["answers_hold"]
    assert found.status == FAILED
    assert "Question q1" in found.summary
    assert "its button to check the answer cannot be used" in found.summary


async def test_marking_that_takes_too_long_is_not_called_wrong(lesson: Any, lab: World) -> None:
    marks = "return given.length === item.answer.length &&"
    waits = (
        "if (item.id === 'q6' && given[0] === item.answer[0]) "
        "{ const end = Date.now() + 12000; while (Date.now() < end); } "
    )
    found = (await lesson(page().replace(marks, waits + marks)))["answers_hold"]
    assert found.status == CheckStatus.COULD_NOT_RUN, found.summary
    assert "ran out of time" in found.summary
    assert "Question q6" in found.proofs[0].content
    assert "Question q1" not in found.proofs[0].content


@pytest.fixture
def out_of_time(lab: World, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Makes a step run out of its time, in visits with that many steps."""

    def begin(steps: int, step: int, visits: int) -> None:
        browse, left = lab.services.sandbox.browse, iter(range(visits))

        async def busy(job_id: str, request: BrowseRequest) -> BrowseResult:
            result = await browse(job_id, request)
            if len(request.steps) < steps or next(left, None) is None:
                return result
            for visit in result.visits:
                late = {"ok": False, "timed_out": True, "error": "Timeout 5000ms exceeded."}
                visit.steps[step] = visit.steps[step].model_copy(update=late)
            return result

        monkeypatch.setattr(lab.services.sandbox, "browse", busy)

    return begin


async def test_a_computer_that_was_busy_once_is_asked_again(
    lesson: Any, out_of_time: Callable[..., None]
) -> None:
    out_of_time(steps=20, step=8, visits=1)
    found = (await lesson(page()))["answers_hold"]
    assert found.status == PASSED, found.summary


async def test_an_expectation_that_ran_out_of_time_is_not_called_wrong(
    lesson: Any, out_of_time: Callable[..., None]
) -> None:
    out_of_time(steps=2, step=1, visits=99)
    found = (await lesson(page()))["interactions_work"]
    assert found.status == CheckStatus.COULD_NOT_RUN, found.summary


async def test_a_number_that_is_accepted_beyond_its_tolerance(lesson: Any) -> None:
    index = next(at for at, each in enumerate(QUESTIONS) if each["kind"] == "number")
    given = _changed(index, answer=["2.01"], tolerance=0.02)
    kept = page(given).replace("(item.tolerance || 0)", "0.5")
    found = (await lesson(kept, knows({given[index]["id"]: ["2.01"]})))["answers_hold"]
    assert found.status == FAILED
    assert "“2.07” is wrong, and the page does not mark it so" in found.summary


async def test_each_wording_that_the_key_accepts_is_tried(lesson: Any) -> None:
    strict = page().replace("item.answer.some((each) =>", "item.answer.slice(0, 1).some((each) =>")
    found = (await lesson(strict))["answers_hold"]
    assert found.status == FAILED
    assert "“% sign” is right, and the page does not mark it so" in found.summary


async def test_a_number_given_with_a_slider_or_in_a_field_with_limits(lesson: Any) -> None:
    index = next(at for at, each in enumerate(QUESTIONS) if each["kind"] == "number")
    given = _changed(index, answer=["3"], tolerance=0)
    solve = knows({given[index]["id"]: ["3"]})
    text = "{ type: 'text', inputmode: item.kind === 'number' ? 'decimal' : 'text', "
    drawn = page(given).replace("disabled: '' }, 'Check'", "}, 'Check'")
    for field in (
        "{ type: item.kind === 'number' ? 'range' : 'text', max: 10, ",
        "{ type: item.kind === 'number' ? 'number' : 'text', min: 0, max: 10, ",
    ):
        changed = drawn.replace(text, field)
        assert changed != drawn
        found = (await lesson(changed, solve))["answers_hold"]
        assert found.status == PASSED, found.summary


async def test_a_second_reading_without_an_answer(lesson: Any) -> None:
    times = iter([["7"], []])
    index = next(at for at, each in enumerate(QUESTIONS) if each["kind"] == "number")
    key = str(QUESTIONS[index]["id"])

    def gives_up(text: str) -> list[dict[str, Any]]:
        return knows({key: next(times)} if f"id: {key}\n" in text else {})(text)

    found = (await lesson(page(), gives_up))["answers_hold"]
    assert found.status == PASSED
    assert "could not settle it" in found.not_tried[0]


@pytest.mark.parametrize(
    ("options", "key", "said", "same"),
    [
        (["<", ">", "="], "<", ">", False),
        (["<", ">", "="], "<", " < ", True),
        (["C", "C#"], "C", "C#", False),
        (["Co", "CO"], "Co", "CO", False),
        (["Route 5", "Route 7"], "Route 5", "route 5.", True),
        (["1.5", "1,5 or 15"], "1.5", "15", False),
    ],
)
def test_options_that_differ_in_a_mark_only(
    options: list[str], key: str, said: str, same: bool
) -> None:
    question = ContentItem(id="q", kind="choice", ask="?", options=options, answer=[key])
    assert agrees(question, SolvedQuestion(id="q", working="", answer=[said])) is same


def test_an_answer_in_another_notation_agrees() -> None:
    light = ContentItem(id="q", kind="number", ask="?", answer=["3e8"])
    assert agrees(light, SolvedQuestion(id="q", working="", answer=["300,000,000"]))
    many = ContentItem(id="q", kind="number", ask="?", answer=["6.02e23"])
    assert agrees(many, SolvedQuestion(id="q", working="", answer=["6.022 × 10^23"]))
    assert not agrees(many, SolvedQuestion(id="q", working="", answer=["6.1e23"]))


async def test_a_question_that_opens_answered(lesson: Any) -> None:
    opened = page().replace(
        "form.addEventListener('submit'",
        "form.querySelector('input[value=\"$30\"]').checked = true; form.addEventListener('submit'",
    )
    found = (await lesson(opened))["answers_hold"]
    assert found.status == FAILED
    assert "Question q2" in found.summary
    assert "already answered" in found.summary


async def test_an_explanation_that_shows_too_early(lesson: Any) -> None:
    told = str(QUESTIONS[3]["explain"])
    found = (await lesson(page().replace("<h2>Six questions</h2>", f"<p>{told}</p>")))[
        "answers_hold"
    ]
    assert found.status == FAILED
    assert "before it is answered" in found.summary


async def test_what_comes_from_the_internet(lesson: Any, lab: World) -> None:
    loads = '<script src="https://cdn.example.com/chart.js"></script></head>'
    checks = await lesson(page().replace("</head>", loads))
    found = checks["runs_alone"]
    assert found.status == FAILED
    assert "https://cdn.example.com/chart.js" in found.summary
    assert checks["controls_respond"].status == PASSED


async def test_a_page_that_never_opens(lesson: Any) -> None:
    found = (await lesson(page().replace("<main>", "<script>for (;;);</script><main>")))[
        "runs_alone"
    ]
    assert found.status == FAILED
    assert found.summary.startswith("It does not open. The page did not finish loading")


async def test_a_sandbox_that_is_too_slow_says_nothing_against_the_page(
    lesson: Any, lab: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browse, limits = lab.services.sandbox.browse, list[float]()

    async def slow(job_id: str, request: BrowseRequest) -> BrowseResult:
        if request.view != "file":
            return await browse(job_id, request)
        limits.append(request.timeout_s)
        # The sandbox itself ends it, with its own words.
        return await browse(job_id, request.model_copy(update={"timeout_s": 0.05}))

    monkeypatch.setattr(lab.services.sandbox, "browse", slow)
    checks = await lesson(page())
    found = checks["runs_alone"]
    assert found.status == CheckStatus.COULD_NOT_RUN
    assert "not finished within" in found.summary
    assert checks["controls_respond"].status == PASSED
    assert min(limits) >= 400, "as long as the other visits get"


async def test_a_control_that_breaks(lesson: Any) -> None:
    broken = page().replace("addEventListener('click', () => print())", "onclick = () => nope()")
    checks = await lesson(broken)
    assert checks["controls_respond"].status == FAILED
    assert "“Print”, used by mouse" in checks["controls_respond"].summary
    assert checks["runs_alone"].status == PASSED


async def test_a_dead_control_on_a_page_that_moves_by_itself(lesson: Any) -> None:
    moving = (
        page()
        .replace(
            '<div class="end">',
            '<p id="clock"></p><div class="end"><button type=button>Hint</button>',
        )
        .replace(
            "</body>",
            "<script>setInterval(() => { document.getElementById('clock')"
            ".textContent = Date.now(); }, 300)</script></body>",
        )
    )
    found = (await lesson(moving))["controls_respond"]
    assert found.status == PASSED
    assert found.not_tried == ["Pressing “Hint” had no effect that a browser can tell."]


async def test_a_control_that_does_nothing_is_only_told(lesson: Any) -> None:
    idle = page().replace('<div class="end">', '<div class="end"><button type=button>Hint</button>')
    found = (await lesson(idle))["controls_respond"]
    assert found.status == PASSED
    assert found.not_tried == ["Pressing “Hint” had no effect that a browser can tell."]


@pytest.mark.parametrize("some", [True, False])
async def test_controls_without_a_turn_are_told_and_not_called_unusable(
    lesson: Any, lab: World, monkeypatch: pytest.MonkeyPatch, some: bool
) -> None:
    browse = lab.services.sandbox.browse

    async def slowly(*arguments: Any) -> Any:
        result = await browse(*arguments)
        now = {"controls_untried": ["Print"], "controls_left": []} | (
            {} if some else {"controls": []}
        )
        visits = [each.model_copy(update=now) for each in result.visits]
        return result.model_copy(update={"visits": visits})

    monkeypatch.setattr(lab.services.sandbox, "browse", slowly)
    found = (await lesson(page()))["controls_respond"]
    assert found.status == (PASSED if some else CheckStatus.COULD_NOT_RUN), found.summary
    assert some or "ran out of time" in found.summary
    assert found.shows == ""
    assert found.not_tried == (["There was no time to try “Print” in every way."] if some else [])


async def test_a_page_without_a_list_of_its_questions(lesson: Any) -> None:
    plain = (
        page()
        .replace('id="content"', 'id="other"')
        .replace("getElementById('content')", "getElementById('other')")
    )
    for each in (plain, plain.replace("data-question", "data-part")):
        found = (await lesson(each))["answers_hold"]
        assert found.status == FAILED
        assert "its answers could not be checked" in found.summary


async def test_a_library_inside_the_page_is_not_shown_to_reviewers(
    lesson: Any, lab: World, reviewer: ScriptedReviewer
) -> None:
    drawn = page().replace(
        "</body>",
        '<canvas id="c" aria-label="Prices"></canvas><script src="shelf/chart.js"></script>'
        "<script>new Chart(c, {type: 'bar', data: {labels: ['Shoes'], datasets: [{data: [60]}]}})"
        "</script></body>",
    )
    sandbox = lab.services.sandbox
    await sandbox.put("job_shelf", "page.html", drawn.encode())
    done = await sandbox.exec("job_shelf", ["inline-libs", "page.html"])
    assert done.exit_code == 0, done.stderr
    whole = (await sandbox.get("job_shelf", "page.html")).decode()
    assert len(whole) > len(drawn) + 100_000
    checks = await lesson(whole)
    assert checks["runs_alone"].status == PASSED, checks["runs_alone"].summary
    seen = "".join(reviewer.shown)
    assert "new Chart(c" in seen
    assert "Chart.js 4.6.4, unchanged" in seen
    assert max(map(len, reviewer.shown)) < len(drawn) + 10_000
