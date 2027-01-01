"""What a reviewer is shown, and what becomes of an objection whose place nobody can find."""

import pytest

from dobby.checks.context import CheckContext
from dobby.checks.keeping import File, kept
from dobby.checks.kinds.every_file import FileOpens
from dobby.checks.records import load
from dobby.checks.registry import CheckResult
from dobby.checks.reviewing import choose_reviewer
from dobby.checks.spots import ShownFile
from dobby.contract import CheckStatus, DeliverableKind, Digest, LookAt, Spot
from dobby.store.tables import CheckRow
from tests.support import documents

from .left import Left
from .reviewer import REVIEWER, SECOND, WORKER, ScriptedReviewer, approve, reject
from .world import World, workbook

FAILED, COULD_NOT_RUN = CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN
SMILE = "\U0001f600"  # two units in UTF-16, one character here
REPORT = f"# Costs {SMILE}\n\nThe **first** supplier costs 512 euros. The second costs 480 euros.\n"
CHART = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200">'
    '<rect x="20" y="20" width="60" height="150" fill="teal"/></svg>'
)


def problem(where: str = "", picture: int = 0, part: str = "") -> dict[str, object]:
    return {
        "where": where,
        "picture": picture,
        "part": part,
        "problem": "The cheaper supplier is not named.",
        "fix": "Name it.",
        "must_fix": True,
    }


def asked(reviewer: ScriptedReviewer, word: str) -> list:
    """The questions whose answer has this field."""
    return [each for each in reviewer.requests if word in str(each.wanted_schema)]


def pictures(request) -> int:
    return sum(message.images for message in request.messages)


async def row(world: World, check_id: str) -> CheckRow:
    async with world.services.database.session() as session:
        return await session.get_one(CheckRow, check_id)


async def places(world: World, check_id: str) -> list[Spot]:
    return [Spot.model_validate(each) for each in (await row(world, check_id)).spots]


# --- What it is shown ------------------------------------------------------------------------


async def test_a_drawing_reaches_the_reviewer_as_a_picture_whatever_it_is_called(lab, reviewer):
    await lab.job("Draw the costs.", ["Shows a bar"])
    await lab.deliver(CHART, kind=DeliverableKind.ANALYSIS, filename="costs.svg")
    reviewer.clause = lambda *_: {**approve("", ""), "quote": "", "picture": 1, "part": "the bar"}
    reviewer.problems = lambda _: [problem(picture=1, part="the bar")]
    checks = await lab.run()
    assert checks["requirement_met"].status == CheckStatus.PASSED
    assert all(pictures(each) == 1 for each in asked(reviewer, "quote"))
    critic = checks["reader_review"]
    assert critic.status == FAILED
    [spot] = await places(lab, critic.id)
    assert (spot.kind, spot.start, spot.part) == ("page", 1, "the bar")


async def test_a_picture_that_nobody_can_see_is_left_to_the_person(world, reviewer):
    """Without a sandbox nothing draws it. A reviewer with nothing before it would invent."""
    await world.job("Draw the costs.", ["Shows a bar"])
    await world.deliver(CHART, kind=DeliverableKind.ANALYSIS, filename="costs.svg")
    checks = await world.run()
    check = checks["requirement_met"]
    assert check.status == COULD_NOT_RUN
    assert not (await row(world, check.id)).own_fault
    assert not asked(reviewer, "quote")


async def test_a_model_that_sees_nothing_judges_the_words_of_slides_and_says_so(lab, reviewer):
    await lab.job("Four slides on costs.", review_model=f"{lab.gateway_id}/{WORKER}")
    await lab.deliver(documents.slides(), kind=DeliverableKind.SLIDES, filename="costs.pptx")
    stored = await row(lab, (await lab.run())["reader_review"].id)
    assert stored.status == CheckStatus.PASSED
    assert "Only the words of “Costs” were judged" in stored.not_tried[0]


async def test_a_picture_is_shown_also_beside_a_file_that_nobody_can_draw(lab, reviewer):
    await lab.job("Draw the costs.", ["Shows a bar"])
    await lab.deliver(b"\x00\x01", kind=DeliverableKind.ANALYSIS, filename="model.bin")
    await lab.deliver(CHART, kind=DeliverableKind.ANALYSIS, filename="costs.svg")
    reviewer.clause = lambda *_: {**approve("", ""), "quote": "", "picture": 1, "part": "the bar"}
    check = (await lab.run())["requirement_met"]
    assert check.status == CheckStatus.PASSED
    assert "“Model” could not be looked at" in (await row(lab, check.id)).not_tried[0]


async def test_a_page_in_a_script_without_spaces_has_words_enough(lab, reviewer):
    await lab.job("公交车报告。", ["说明公交车的数量"])
    text = "二零二七年三月全市共有一百零四辆电动公交车投入运营。" * 12
    page = f"<!doctype html><html lang='zh'><body><p>{text}</p></body></html>"
    await lab.deliver(page, filename="buses.html")
    assert (await lab.run())["requirement_met"].status == CheckStatus.PASSED
    assert not any(pictures(each) for each in asked(reviewer, "quote"))


async def test_a_picture_with_many_words_is_a_picture(lab, reviewer):
    await lab.job("Draw the costs.", ["Shows a bar"])
    words = "".join(f'<text x="5" y="{n * 9}">Supplier number {n}</text>' for n in range(1, 21))
    chart = CHART.replace("</svg>", f"{words}</svg>")
    await lab.deliver(chart, kind=DeliverableKind.ANALYSIS, filename="costs.svg")
    await lab.run()
    assert {pictures(each) for each in asked(reviewer, "quote")} == {1}


async def test_nobody_is_asked_about_a_file_that_shows_nothing(world, reviewer):
    await world.job("Train a model.", ["It is small"])
    await world.deliver(b"\x00\x01", kind=DeliverableKind.ANALYSIS, filename="model.bin")
    assert (await world.run())["requirement_met"].status == COULD_NOT_RUN
    assert not asked(reviewer, "quote")


async def test_a_short_text_is_read_and_not_drawn(lab, reviewer):
    await lab.job("Which is cheaper?", ["Names the cheaper one"])
    await lab.deliver("The second supplier is cheaper, at 480 euros.\n", filename="answer.md")
    assert (await lab.run())["requirement_met"].status == CheckStatus.PASSED
    assert not any(pictures(each) for each in asked(reviewer, "quote"))


# --- Where its objection is ------------------------------------------------------------------


async def test_the_place_is_kept_as_the_person_sees_it(world, reviewer):
    await world.job("Compare the two.")
    offer = await world.source("The first supplier costs 512 euros.")
    claim = await world.claim("The first costs 512 euros", offer, "costs 512 euros")
    text = REPORT.replace("512 euros.", f"512 euros.[^c{claim.number}]")
    await world.deliver(text)
    reviewer.problems = lambda _: [problem("The first supplier costs 512 euros.")]
    check = (await world.run())["reader_review"]
    stored = await row(world, check.id)
    [spot] = await places(world, check.id)
    start, end = spot.text_start or 0, spot.text_end or 0
    marked = text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")
    assert marked.startswith("The **first** supplier costs 512 euros.")
    assert stored.about == [f"claim:{claim.number}"]


async def test_a_cell_is_a_place(world, reviewer):
    await world.job("Add up the costs.")
    await world.deliver(
        workbook({"A1": "Total", "B1": 512}), kind=DeliverableKind.SPREADSHEET, filename="c.xlsx"
    )
    reviewer.problems = lambda _: [problem("Costs!B1")]
    check = (await world.run())["reader_review"]
    [spot] = await places(world, check.id)
    assert (spot.kind, spot.cells) == ("cells", "Costs!B1")


# --- An objection without a place ------------------------------------------------------------


async def test_an_objection_is_asked_about_once_more_and_gets_its_place(world, reviewer):
    await world.job("Compare the two.")
    await world.deliver(REPORT)
    reviewer.problems = lambda _: [problem("Nobody says which is cheaper")]
    reviewer.placed = lambda _: {
        "seen": "Two prices.",
        "holds": True,
        "where": "The second costs 480 euros.",
    }
    check = (await world.run())["reader_review"]
    assert check.status == FAILED
    assert [e.words for e in await places(world, check.id)] == ["The second costs 480 euros."]
    [question] = asked(reviewer, "holds")
    assert "The cheaper supplier is not named." in str(question.messages)


async def test_an_objection_that_does_not_hold_is_dropped(world, reviewer):
    await world.job("Compare the two.")
    await world.deliver(REPORT)
    reviewer.problems = lambda _: [problem("Nobody says which is cheaper")]
    reviewer.placed = lambda _: {"seen": "It is named.", "holds": False, "where": ""}
    assert (await world.run())["reader_review"].status == CheckStatus.PASSED


async def test_what_stays_without_a_place_is_the_reviewers_fault_and_is_kept(world, reviewer):
    await world.job("Compare the two.")
    await world.deliver(REPORT)
    reviewer.problems = lambda _: [problem("Nobody says which is cheaper")]
    check = (await world.run())["reader_review"]
    assert check.status == COULD_NOT_RUN
    assert (await row(world, check.id)).own_fault
    assert "The cheaper supplier is not named." in check.proofs[0].content
    assert len(asked(reviewer, "must_fix")) == 2, "the last try starts without the first answer"


async def test_who_is_asked_again_sees_what_the_objection_rests_on(world, reviewer):
    """Shown only the work, it would call every objection untrue that compares it with something."""
    await world.job("Compare the two, and say by when we have to sign.")
    await world.deliver(REPORT)
    await world.deliver("supplier,euros\nfirst,498\n", filename="costs.csv")
    reviewer.problems = lambda _: [problem("Sign by the end of May")]
    await world.run()
    question = str(asked(reviewer, "holds")[0].messages)
    assert "by when we have to sign" in question
    assert "first,498" in question


async def test_a_reviewer_with_a_hundred_objections_is_not_asked_a_hundred_times(world, reviewer):
    await world.job("Compare the two.")
    await world.deliver(REPORT)
    reviewer.problems = lambda _: [problem(f"Words that are nowhere {n}") for n in range(100)]
    assert (await world.run())["reader_review"].status == COULD_NOT_RUN
    assert len(asked(reviewer, "holds")) == 5


async def test_a_second_model_that_is_gone_leaves_the_first_answer(world, reviewer):
    settings = await world.services.preferences.get()
    there = settings.model_copy(update={"review_model": f"{world.gateway_id}/checks/retired"})
    await world.services.preferences.put(there, "Owner")
    await world.job("Compare the two.", ["Names a price"])
    await world.deliver(REPORT)
    reviewer.clause = lambda *_: reject("No price.", "Prices are not given")
    check = (await world.run())["requirement_met"]
    assert "called this “not met”" in check.summary
    assert (await row(world, check.id)).own_fault


async def test_the_last_try_goes_to_the_second_model(world, reviewer):
    settings = await world.services.preferences.get()
    there = settings.model_copy(update={"review_model": f"{world.gateway_id}/{SECOND}"})
    await world.services.preferences.put(there, "Owner")
    await world.job("Compare the two.", ["Names a price"])
    await world.deliver(REPORT)
    reviewer.clause = lambda *_: reject("No price.", "Prices are not given")
    check = (await world.run())["requirement_met"]
    questions = [e for e in asked(reviewer, "other_reading") if "Names a price" in str(e.messages)]
    assert [each.model for each in questions] == [REVIEWER, REVIEWER, SECOND]
    assert check.status == COULD_NOT_RUN


async def test_no_second_model_when_it_did_the_work(world, reviewer):
    await world.job("Compare the two.")
    settings = await world.services.preferences.get()
    worker = settings.model_copy(update={"review_model": f"{world.gateway_id}/{WORKER}"})
    async with world.services.database.session() as session:
        records = await load(session, settings, world.job_id)
    assert choose_reviewer(records, worker).second == ""


# --- Two readings ----------------------------------------------------------------------------


async def test_the_other_reading_of_a_line_is_kept(world, reviewer):
    await world.job("Compare the two.", ["Names the best supplier"])
    await world.deliver(REPORT)
    other = "Best could mean the cheapest, which is the second."
    place = "The second costs 480 euros."
    reviewer.clause = lambda *_: {**reject("It names none.", place), "other_reading": other}
    check = (await world.run())["requirement_met"]
    stored = await row(world, check.id)
    assert (check.status, stored.other_reading) == (FAILED, other)

    reviewer.clause = approve
    await world.checks.run(world.job_id, again={check.id})
    check = (await world.now())["requirement_met"]
    stored = await row(world, check.id)
    assert (check.status, stored.other_reading) == (COULD_NOT_RUN, other)
    [spot] = await places(world, check.id)
    assert spot.words == place, "the place of the fault outlives the second reading"


@pytest.mark.parametrize("field", ["quote", "part"])
async def test_a_page_that_is_not_there_is_no_place(world, reviewer, field):
    await world.job("Compare the two.", ["Names a price"])
    await world.deliver(REPORT)
    reviewer.clause = lambda *_: (
        {**reject("It is empty."), field: "page 9, the table"}
        | ({"picture": 9} if field == "part" else {})
    )
    check = (await world.run())["requirement_met"]
    assert check.status == COULD_NOT_RUN
    assert "could not show where" in check.summary


# --- Whose fault it is -----------------------------------------------------------------------


async def test_a_check_by_code_that_breaks_is_tried_once_more(world, monkeypatch):
    await world.job("Compare the two.")
    await world.deliver(REPORT)
    runs = 0
    run = FileOpens.run

    async def breaks(checker: FileOpens, ctx: CheckContext) -> CheckResult:
        nonlocal runs
        runs += 1
        if runs == 1:
            raise RuntimeError("gone")
        return await run(checker, ctx)

    monkeypatch.setattr(FileOpens, "run", breaks)
    assert (await world.run())["file_opens"].status == CheckStatus.PASSED

    async def broken(*_: object) -> CheckResult:
        raise RuntimeError("gone")

    monkeypatch.setattr(FileOpens, "run", broken)
    await world.deliver(f"{REPORT}\nMore.\n")
    check = (await world.run())["file_opens"]
    assert check.status == COULD_NOT_RUN
    assert (await row(world, check.id)).own_fault


async def test_facts_that_differ_are_named_by_their_keys(world):
    await world.job("Compare the two.")
    first = await world.deliver("The hall costs 90 euros.\n", filename="a.md")
    second = await world.deliver("The hall costs 80 euros.\n", filename="b.md")
    await world.fact("hall_cost", "90", [first, second], unit="euros")
    check = (await world.run())["facts_agree"]
    assert check.status == FAILED
    assert (await row(world, check.id)).about == ["fact:hall_cost"]


SHOP = "import math\n\n\ndef total(prices, tax=0.19):\n    return math.fsum(prices) * (1 + tax)\n"


@pytest.mark.parametrize(
    ("filename", "content", "path"),
    [
        ("shop.py", SHOP, ""),
        (
            "shop.zip",
            documents.zipped({"shop/shop.py": SHOP, "shop/README.md": "# Shop\n"}),
            "shop/shop.py",
        ),
    ],
)
async def test_a_place_in_code_is_named_by_its_lines(world, reviewer, filename, content, path):
    """The page shows code with numbered lines, and marks nothing else in it."""
    await world.job("Write the till.")
    await world.deliver(content, kind=DeliverableKind.SOFTWARE, filename=filename)
    reviewer.problems = lambda _: [problem("def total(prices, tax=0.19):\n    return math.fsum")]
    [spot] = await places(world, (await world.run())["reader_review"].id)
    assert (spot.kind, spot.path, spot.start, spot.end) == ("lines", path, 4, 5)


async def test_a_place_in_the_source_of_a_page_is_named_by_its_lines(world, reviewer):
    page = (
        "<!doctype html>\n<html lang='en'>\n<body>\n<p>The tax is 19 percent.</p>\n</body></html>"
    )
    await world.job("Explain the tax.")
    await world.deliver(page, kind=DeliverableKind.INTERACTIVE, filename="tax.html")
    reviewer.problems = lambda _: [problem("The tax is 19 percent.")]
    [spot] = await places(world, (await world.run())["reader_review"].id)
    assert (spot.kind, spot.start, spot.end) == ("lines", 4, 4)


def test_a_place_in_code_moves_with_its_lines() -> None:
    """Somebody wrote two lines above it after the round had ended."""
    left = Left()
    text = "<p>One</p>\n<p>The tax is 19 percent.</p>\n"
    file = ShownFile(left.files[0].id, 1, pages=0, shown=text, words=text, code={"": text})
    stored = Digest(look_at=[LookAt(head="The tax", spot=file.find("The tax is 19 percent.")[0])])
    now = kept(stored, left.now(), {file.id: File(2, f"<html>\n<body>\n{text}")})
    [look] = now.look_at
    assert look.spot
    assert (look.spot.version, look.spot.start, look.spot.end) == (2, 4, 4)
