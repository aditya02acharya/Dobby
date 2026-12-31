"""What counts as standing still. Pure functions, and one long document."""

import pytest

from dobby.contract import JobStatus
from dobby.engine.stall import Level, Position, next_level, repetition
from tests.support.web import Site

from .harness import Engine
from .script import Script, submits, use, writes
from .test_whole_jobs import substantial

FILE = "Bus report.md"


def climb(steps: list[str], rounds: int) -> list[Level]:
    """The levels reached when these steps go on and none of them brings anything."""
    level, reacted, reached = Level.NONE, 0, []
    for number in range(1, rounds + 1):
        done = [steps[each % len(steps)] for each in range(number)]
        since = number - reacted if level else 0
        higher = next_level(Position(done, number, level, since))
        if higher != level:
            level, reacted = higher, number
            reached.append(level)
    return reached


def test_going_round_in_circles_climbs_to_the_end() -> None:
    ladder = [Level.NUDGE, Level.CHANGE_APPROACH, Level.FRESH_CONTEXT, Level.STOP]
    assert climb(["a"], 25) == ladder
    assert climb(["a", "b", "c"], 40) == ladder


def test_fruitless_steps_that_all_differ_are_only_nudged() -> None:
    assert climb([str(number) for number in range(60)], 60) == [Level.NUDGE]


@pytest.mark.parametrize(
    ("steps", "period"), [("aaa", 1), ("abab", 2), ("abcabc", 3), ("abcd", None), ("aa", None)]
)
def test_what_repeats(steps: str, period: int | None) -> None:
    assert repetition(list(steps)) == period


async def test_a_long_document_in_many_parts_is_not_a_standstill(
    engine: Engine, script: Script, site: Site
) -> None:
    """Fourteen steps of reading once passed for fourteen steps without progress."""
    lines = "".join(
        f"<p>Depot {n} holds {n * 7} buses that wait for parts.</p>" for n in range(3000)
    )
    site.html("/long", f"<title>Depots</title>{lines}")
    script.triage = substantial()

    def work(request):
        if not request.results("open_page"):
            return use(request, "open_page", url=f"{site.url}/long")
        read = len(request.results("read_source"))
        if read < 24:
            return use(request, "read_source", source=1, start=(read + 1) * 4_000)
        return (
            submits(request)
            if request.results("write_deliverable")
            else writes(request, "104 buses are electric.", FILE)
        )

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert not await engine.events(job_id, "stall.entered")
    told = [m.text for m in script.work_requests[-1].messages if m.role == "user"]
    assert sum("You have taken twenty steps" in text for text in told) == 1


async def test_the_same_page_again_and_again_is_stopped(
    engine: Engine, script: Script, site: Site
) -> None:
    site.html("/buses", "<title>Buses</title><p>104 buses are electric.</p>")
    script.triage = substantial()

    def work(request):
        if "The work on this job ends now" in request.system:
            return submits(request)
        if not request.results():
            return use(request, "list_files")
        return use(request, "open_page", url=f"{site.url}/buses")

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.ended_by == "stuck"
    [first, *_] = await engine.events(job_id, "stall.entered")
    assert first.data["level"] == "nudge"
    # What came before the circle is no part of it.
    assert first.data["obstacle"] == "The same step (open_page) keeps giving the same result."
    assert (await engine.job(job_id)).step < 25
