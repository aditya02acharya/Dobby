"""From an ending over what somebody decides about it to the next one, over the routes that the
page calls. What was decided holds, and nobody is asked for it again."""

import re
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from sqlalchemy import update

from dobby.contract import ClauseOrigin, CommandKind, JobStatus
from dobby.main import create_app
from dobby.store.tables import ClauseRow

from .harness import Engine
from .script import Script, answer, is_met, submits, use, writes
from .test_whole_jobs import substantial

OPENS, COSTS = "The hall opens in autumn 2031.", "A coach costs 410 euros a day."
MONTH, PRICE = "It gives the month.", "It gives the price of a coach."
TWO = substantial(
    deliverables=[{"kind": "document", "title": "Opening"}],
    clauses=[
        {"text": MONTH, "words": "electric", "how_checked": "Read it."},
        {"text": PRICE, "words": "buses", "how_checked": "Read it."},
    ],
)


class Page:
    def __init__(self, engine: Engine, http: httpx2.AsyncClient) -> None:
        self.engine, self.http, self.job = engine, http, ""

    async def begins(self) -> None:
        self.job = await self.engine.add_job()
        self.engine.start()

    async def ends(self) -> dict[str, Any]:
        await self.engine.until_done(self.job)
        return (await self.http.get(f"/jobs/{self.job}")).json()

    async def decides(self, ask: dict[str, Any], **given: Any) -> dict[str, Any]:
        said = await self.http.post(f"/jobs/{self.job}/asks/{ask['id']}/answer", json=given)
        assert said.status_code == 200, said.text
        return said.json()

    async def goes_on(self) -> dict[str, Any]:
        self.engine.clock.advance(60)
        begun = await self.http.post(f"/jobs/{self.job}/changes", json={})
        assert begun.status_code == 201, begun.text
        return await self.ends()


@pytest.fixture
async def page(engine: Engine) -> AsyncIterator[Page]:
    transport = httpx2.ASGITransport(app=create_app(engine.services))
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost/api") as http:
        yield Page(engine, http)


def _asks(job: dict[str, Any]) -> list[dict[str, Any]]:
    return job["outcome"]["digest"]["asks"]


def _writes_until(wanted: str, first: str, second: str):
    """Writes the second text once these words were said, and submits what is written."""

    def work(request):
        text = second if wanted in str(request.messages) else first
        done = any(each.arguments.get("text") == text for each in request.results())
        return submits(request) if done else writes(request, text, "opening.md")

    return work


def _asks_about_each(request):
    ready = {"replaces": "", "says": "", "reason": "", "working": ""}
    keep = ready | {"label": "It may", "follows": "It stays.", "act": "settle", "does": ""}
    change = ready | {"label": "No", "follows": "It is right.", "act": "change", "does": "Do it."}
    findings = request.last_user.split("<findings>")[1].split("</findings>")[0]
    found = re.findall(r"^(F\d+).*?In the work: ([^\n]*)", findings, re.MULTILINE | re.DOTALL)
    asks = [
        {
            "causes": [name],
            "question": f"May {name} stay?",
            "look_for": "It is open.",
            "where": [place],
            "only_they_have_it": False,
            "answers": [keep, change, change | {"label": "Leave it out", "does": "Cut it."}],
        }
        for name, place in found
    ]
    return answer(request, asks=asks, corrections=[], looks=[], holds="", rests_on="")


async def test_a_reviewer_hears_what_was_decided_and_none_of_the_findings(
    script: Script, page: Page
) -> None:
    """No two reviewers word an objection alike, so the accepted one would be asked again."""
    judged: list[str] = []

    def review(request):
        asked = request.last_user.split("</content>")[1]
        judged.append(asked)
        if MONTH in asked and "accepted it" not in asked:
            seen = f"No month, reading {len(judged)}."
            return answer(request, verdict="not_met", seen=seen, quote=OPENS, missing="The month.")
        if PRICE in asked and "It is 420" not in asked:
            return answer(
                request, verdict="not_met", seen="An old price.", quote=COSTS, missing="Today's."
            )
        return is_met(request)

    first = f"{OPENS}\n\n{COSTS}"
    script.work = _writes_until("It is 420", first, first.replace("410", "420"))
    script.triage, script.review, script.digest = TWO, review, _asks_about_each
    await page.begins()
    month, price = _asks(await page.ends())
    await page.decides(month, answer=0)
    await page.decides(price, words="It is 420 now.")
    judged.clear()
    job = await page.goes_on()
    assert (job["status"], job["round"], _asks(job)) == ("complete", 2, [])
    whole = next(each for each in judged if "everything this request asks for" in each)
    assert "May F1 stay? It may" in whole
    assert "It is 420 now." in whole
    assert "Go on from the result" not in str(judged)


async def test_what_the_result_has_to_have_is_a_line_once_it_was_said(
    engine: Engine, script: Script, page: Page
) -> None:
    script.triage, script.digest = TWO, _asks_about_each
    script.work = _writes_until("Velmora stands", OPENS, f"{OPENS} It is in Velmora.")
    await page.begins()
    await page.ends()
    async with engine.services.database.session() as session:
        lines = update(ClauseRow).where(ClauseRow.job_id == page.job)
        await session.execute(lines.values(required=False))
    await engine.services.gate.reconsider(page.job)
    [question] = _asks(await page.ends())
    await page.decides(question, words="Velmora stands in it.")
    job = await page.goes_on()
    assert (job["status"], _asks(job)) == ("complete", [])
    [line] = [each for each in job["brief"]["clauses"] if each["required"]]
    assert (line["text"], line["origin"]) == ("Velmora stands in it.", ClauseOrigin.WRITTEN)


async def test_an_email_that_is_left_out_leaves_nothing_to_check_again(
    engine: Engine, script: Script, mail, page: Page
) -> None:
    """The end closes it, which is nothing new about the text."""

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, OPENS, "opening.md")
        return use(
            request,
            "propose_email",
            to=["ann@example.com"],
            subject="Coach",
            body="We take it.",
            terms="",
        )

    script.triage, script.work = TWO, work
    await page.begins()
    await engine.until_status(page.job, JobStatus.WAITING)
    engine.clock.advance(60)
    await engine.tell(page.job, CommandKind.FINISH)
    [question] = _asks(await page.ends())
    leave = next(n for n, each in enumerate(question["answers"]) if each["act"] == "settle")
    job = await page.decides(question, answer=leave)
    assert (job["status"], job["outcome"]["digest"]["still_to_do"]) == ("complete", [])
    assert not mail.messages
