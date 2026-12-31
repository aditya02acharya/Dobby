"""Setting out a choice, on the real services: what is refused, what is kept, what is asked."""

from dataclasses import replace

import pytest
from sqlalchemy import select

from dobby.contract import ClaimKind, CommandKind, CommandTiming, Importance, ImportanceChange
from dobby.core.errors import Invalid
from dobby.store.tables import ChoiceRow, CommandRow, JobRow, QuestionRow
from tests.support.clock import FakeClock

OFFERS = "Brandt asks 48,000 € and needs 8 weeks. Kranz asks 40,000 € and needs 14 weeks."
REQUEST = "Which supplier should we take? Price matters a lot to us, and we need a warranty."


@pytest.fixture
async def job(services, job):
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.request, row.to_choose = REQUEST, True
    return row


@pytest.fixture
async def offers(services, job) -> int:
    """The number of a claim that has every figure."""
    claim = await services.evidences.claim(job.id, OFFERS, ClaimKind.INTERPRETATION, working=OFFERS)
    return claim.number


@pytest.fixture
def draft(offers):
    def make(**changes):
        values = [
            {"option": option, "criterion": name, "value": value, "claim": offers}
            for option, cells in (("Brandt", (48_000, 8)), ("Kranz", (40_000, 14)))
            for name, value in zip(("price", "delivery time"), cells, strict=True)
        ]
        given = {
            "question": "Which supplier should we take?",
            "options": ["Brandt", "Kranz"],
            "criteria": [
                {"name": "price", "better": "low", "unit": "€", "importance": "much",
                 "words": "Price matters a lot"},
                {"name": "delivery time", "better": "low", "unit": "weeks"},
            ],
            "values": values,
        }  # fmt: skip
        return given | changes

    return make


async def test_code_says_what_comes_first_and_how_to_write_it(use, draft) -> None:
    result = await use("weigh_options", **draft())
    assert "Choice 1. Brandt comes first" in result.text
    assert "| Brandt | 48,000 € [^c1] | 8 weeks [^c1] |" in result.text
    assert f"put [^c{result.data['claim']}] after it" in result.text
    assert "You assume how much this counts: delivery time." in result.text


async def test_the_tool_is_only_there_when_somebody_has_to_choose(tools, context) -> None:
    tool = tools["weigh_options"]
    assert not tool.available(context())
    assert tool.available(replace(context(), to_choose=True))


def _criterion(**changes):
    return [{"name": "price", "better": "low", "unit": "€"} | changes]


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"criteria": _criterion(words="Price is all that matters")}, "Nobody said"),
        ({"criteria": _criterion(limit=50_000)}, "only the person's to set"),
        ({"criteria": _criterion(name="nationality of the staff")}, "may not count in a choice"),
        ({"criteria": _criterion(name="age"), "people": True}, "may not count in a choice"),
        ({"criteria": _criterion(name="built", unit="")}, "There is no criterion"),
        ({"options": ["Brandt", "brandt"]}, "name of its own"),
        ({"instead": "Kranz"}, "Say in because"),
        ({"choice": 4}, "There is no choice 4"),
        ({"criteria": _criterion(words="Price")}, "Nobody said"),
        ({"criteria": _criterion(words="e matters a l")}, "Nobody said"),
        ({"criteria": _criterion(limit=50, limit_words="Price matters a lot")}, "does not give 50"),
        (
            {"criteria": _criterion(unit="yes or no", limit=0, limit_words="need a warranty")},
            "what has to be there",
        ),
        ({"question": "Which of the three candidates should we take?"}, "Set people to true"),
    ],
)
async def test_what_is_refused(use, draft, changes, says) -> None:
    given = draft(**changes)
    if "criteria" in changes and "built" not in str(changes):
        given["values"] = []
    with pytest.raises(Exception, match=says):
        await use("weigh_options", **given)


async def test_every_value_rests_on_something(use, draft, offers) -> None:
    given = draft()
    cell = given["values"][0]
    given["values"][0] = cell | {"value": 47_000}
    with pytest.raises(Invalid, match="does not say that"):
        await use("weigh_options", **given)
    given["values"][0] = cell | {"claim": None}
    with pytest.raises(Invalid, match="nothing to rest on"):
        await use("weigh_options", **given)
    given["values"][0] = cell | {"claim": None, "reason": "Judged from their brochure."}
    result = await use("weigh_options", **given)
    assert "your judgement: price of Brandt" in result.text


async def test_a_figure_of_another_option_is_no_basis(use, draft) -> None:
    given = draft()
    given["values"][0]["value"], given["values"][2]["value"] = 40_000, 48_000
    with pytest.raises(Invalid, match="which c1 says of Kranz"):
        await use("weigh_options", **given)


async def test_a_number_in_the_request_is_no_value_unless_it_names_the_option(
    use, draft, services, job
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.request = f"{REQUEST} Here are 3 offers. Kranz promised us 9 weeks."
    given = draft()
    given["values"][3] |= {"value": 3, "claim": None}
    with pytest.raises(Invalid, match="nothing to rest on"):
        await use("weigh_options", **given)
    given["values"][3]["value"] = 9
    assert "| Kranz | 40,000 € [^c1] | 9 weeks |" in (await use("weigh_options", **given)).text


async def test_people_are_set_out_with_years_and_times(use, draft) -> None:
    """Nothing is worked out from them, so nothing has to be counted from zero."""
    given = draft(question="Who can take the early shift?", people=True)
    given["criteria"] = [{"name": "licence since", "better": "low", "unit": ""}]
    given["values"] = [
        {"option": option, "criterion": "licence since", "value": year, "reason": "Their file."}
        for option, year in (("Brandt", 2019), ("Kranz", 2021))
    ]
    with pytest.raises(Invalid, match="calendar years"):
        await use("weigh_options", **given | {"people": False, "question": "Which one?"})
    assert "| Brandt | 2019 |" in (await use("weigh_options", **given)).text


async def test_no_figure_without_an_end_is_taken(use, draft) -> None:
    given = draft()
    given["values"][0] |= {"value": float("inf"), "claim": None, "reason": "Very dear."}
    with pytest.raises(ValueError, match="finite"):
        await use("weigh_options", **given)


async def test_the_mark_stays_while_question_and_values_do(use, draft) -> None:
    first = await use("weigh_options", **draft())
    counts_more = draft()
    counts_more["criteria"][1]["importance"] = "most"
    again = await use("weigh_options", **counts_more)
    assert again.data["claim"] == first.data["claim"]
    reworded = await use("weigh_options", **draft(question="Who should deliver?"), choice=1)
    assert reworded.data["number"] == 1
    assert reworded.data["claim"] != first.data["claim"]


async def test_what_is_left_out_stays_unknown(use, draft, services, job) -> None:
    given = draft()
    given["values"].pop()
    result = await use("weigh_options", **given)
    assert "| Kranz | 40,000 € [^c1] | not known |" in result.text
    [choice] = await services.choice_reader.of_job(job.id)
    assert choice.close
    assert choice.options[0].name == "Kranz"
    assert choice.options[0].values[1].text == ""


async def questions(services, job) -> list[QuestionRow]:
    async with services.database.session() as session:
        rows = await session.scalars(select(QuestionRow).where(QuestionRow.job_id == job.id))
        return list(rows)


async def test_an_assumed_importance_is_asked_once_and_only_when_it_decides(
    use, draft, services, job
) -> None:
    await use("weigh_options", **draft())
    [question] = await questions(services, job)
    assert question.asked
    assert question.text == (
        "“Which supplier should we take?”: how much does delivery time count for you?"
    )
    assert question.assumption == "Delivery time counts some."
    assert question.options == ["Delivery time counts a little."]
    assert question.why == "If delivery time counted a little, Kranz would come first."
    await use("weigh_options", **draft())
    assert len(await questions(services, job)) == 1, "the same thing is not asked twice"


async def test_nothing_is_asked_when_no_assumption_decides(use, draft, services, job) -> None:
    clear = draft()
    clear["values"][3] |= {"value": 8, "claim": None, "reason": "They have it in stock."}
    await use("weigh_options", **clear)
    assert await questions(services, job) == []


async def test_a_click_on_the_offered_answer_holds_at_once(use, draft, services, job) -> None:
    await use("weigh_options", **draft())
    [question] = await questions(services, job)
    owner = (await services.people.everyone())[0]
    await services.briefs.answer(job.id, question.id, question.options[0], owner)
    [choice] = await services.choice_reader.of_job(job.id)
    assert choice.winner == "Kranz"
    assert choice.criteria[1].set_by == owner.name


async def test_what_a_person_set_stays_when_the_agent_weighs_again(
    use, draft, services, job
) -> None:
    await use("weigh_options", **draft())
    [choice] = await services.choice_reader.of_job(job.id)
    owner = (await services.people.everyone())[0]
    change = ImportanceChange(criterion="delivery time", importance=Importance.NONE)
    changed = await services.choices.set_importance(job.id, choice.id, change, owner)
    assert (choice.winner, changed.winner) == ("Brandt", "Kranz")
    [question] = await questions(services, job)
    assert not question.is_open, "they have said it on the page, so nobody asks any more"

    result = await use("weigh_options", **draft())
    assert "Kranz comes first" in result.text
    [again] = await services.choice_reader.of_job(job.id)
    assert (again.id, again.criteria[1].importance) == (choice.id, Importance.NONE)
    renamed = draft(criteria=[*draft()["criteria"][:1], {"name": "wait", "better": "low"}])
    renamed["values"] = renamed["values"][::2]
    with pytest.raises(Invalid, match="Keep it, under that name"):
        await use("weigh_options", **renamed)


async def test_what_they_say_later_counts_more_than_what_they_set(
    use, draft, services, job, clock: FakeClock
) -> None:
    await use("weigh_options", **draft())
    [choice] = await services.choice_reader.of_job(job.id)
    owner = (await services.people.everyone())[0]
    change = ImportanceChange(criterion="delivery time", importance=Importance.NONE)
    await services.choices.set_importance(job.id, choice.id, change, owner)
    clock.advance(60)
    async with services.database.session() as session:
        session.add(
            CommandRow(
                job_id=job.id,
                number=1,
                kind=CommandKind.STEER,
                timing=CommandTiming.NOW,
                by=owner.name,
                text="Speed counts most after all.",
                at=services.clock.now(),
            )
        )
    given = draft()
    given["criteria"][1] |= {"importance": "most", "words": "Speed counts most after all"}
    assert "Brandt comes first" in (await use("weigh_options", **given)).text


async def test_people_are_set_out_and_not_ranked(use, draft, services, job) -> None:
    result = await use("weigh_options", **draft(people=True))
    assert "Recommend nobody and rank nobody" in result.text
    [choice] = await services.choice_reader.of_job(job.id)
    assert (choice.winner, choice.close) == (None, False)
    assert await questions(services, job) == []


async def test_two_choices_of_one_job_have_their_own_numbers(use, draft, services, job) -> None:
    await use("weigh_options", **draft())
    other = draft(question="Which supplier for the second building?")
    with pytest.raises(Invalid, match="choice: 1 if this is the same decision, or choice: 2"):
        await use("weigh_options", **other)
    await use("weigh_options", **other, choice=2)
    async with services.database.session() as session:
        rows = await session.scalars(select(ChoiceRow).order_by(ChoiceRow.number))
        assert [row.number for row in rows] == [1, 2]
