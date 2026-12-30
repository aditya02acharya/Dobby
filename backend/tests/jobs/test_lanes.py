from datetime import timedelta

from dobby.jobs.lanes import segments
from dobby.store.tables import EventRow
from tests.support.rows import MOMENT


def at(minute: float):
    return MOMENT + timedelta(minutes=minute)


def status(minute: float, status: str) -> EventRow:
    data = {"status": status, "waiting_for": ""}
    return EventRow(job_id="job_1", type="job.status", actor="engine", at=at(minute), data=data)


def event(minute: float, type_: str) -> EventRow:
    return EventRow(job_id="job_1", type=type_, actor="engine", at=at(minute), data={})


def drawn(*history: EventRow) -> list[tuple]:
    found = []
    for segment in segments(history):
        end = segment.end and (segment.end - MOMENT).total_seconds() / 60
        found.append((segment.state.value, (segment.start - MOMENT).total_seconds() / 60, end))
    return found


def test_a_job_that_has_not_started_has_an_empty_lane():
    assert drawn() == []
    assert drawn(status(0, "queued")) == []


def test_states_follow_each_other_and_the_last_one_is_open():
    assert drawn(status(0, "running"), status(4, "waiting"), status(9, "running")) == [
        ("working", 0, 4),
        ("waiting", 4, 9),
        ("working", 9, None),
    ]


def test_time_in_the_queue_is_a_gap():
    assert drawn(status(0, "running"), status(2, "queued"), status(5, "running")) == [
        ("working", 0, 2),
        ("working", 5, None),
    ]


def test_working_without_finding_anything_is_drawn_as_that():
    history = [status(0, "running"), event(3, "stall.entered"), event(8, "stall.left")]
    assert drawn(*history) == [("working", 0, 3), ("nothing_new", 3, 8), ("working", 8, None)]


def test_a_stalled_job_that_waits_is_waiting():
    history = [status(0, "running"), event(3, "stall.entered"), status(4, "waiting")]
    assert drawn(*history)[-1] == ("waiting", 4, None)


def test_a_state_without_any_length_is_left_out():
    assert drawn(status(0, "running"), status(3, "waiting"), status(3, "running")) == [
        ("working", 0, 3),
        ("working", 3, None),
    ]


def test_the_end_of_a_job_ends_its_lane():
    assert drawn(status(0, "running"), status(6, "complete")) == [("working", 0, 6)]
