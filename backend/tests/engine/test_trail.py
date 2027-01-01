"""What an agent did in steps that left its view, and how the work stands beside it."""

from datetime import UTC, datetime, timedelta

from dobby.actions.records import BY_LIMITS
from dobby.contract import ActionStatus, Verb
from dobby.core.tokens import text_tokens
from dobby.engine import wording
from dobby.engine.stand_of_work import Known, fitted
from dobby.engine.trail import Call, out_of_view, trail
from dobby.store.tables import ActionRow, DecisionRow, ToolCallState

DONE, FAILED = ToolCallState.DONE, ToolCallState.FAILED


def call(number: int, tool: str = "open_page", *, error: str = "", about: str = "") -> Call:
    return Call(number, number, tool, about, FAILED if error else DONE, error, 1_200)


def test_every_line_has_the_number_that_opens_the_whole_result() -> None:
    assert trail([call(7, about="Costs of a depot")], 500) == (
        "- r7 open_page “Costs of a depot”, 1,200 characters"
    )


def test_a_failure_comes_first_and_says_why_so_that_nobody_repeats_it() -> None:
    calls = [call(n) for n in range(1, 400)]
    calls[3] = call(4, "open_page", error="The archive is behind\na sign-in.", about="archive")
    lines = trail(calls, 400).splitlines()
    assert lines[0] == "- r4 open_page “archive” failed: The archive is behind a sign-in."
    assert lines[-2] == "- r399 open_page, 1,200 characters", "then the newest"
    shown = len(lines) - 1
    assert lines[-1] == f"- and {399 - shown} more, which recall finds by words"
    assert text_tokens("\n".join(lines)) <= 420


def test_calls_too_old_to_be_loaded_are_counted_all_the_same() -> None:
    assert trail([call(1_001)], 500, earlier=1_000).splitlines()[-1] == (
        "- and 1000 more, which recall finds by words"
    )


def test_a_call_that_only_says_that_it_was_done_needs_no_line() -> None:
    assert trail([call(1, "take_note"), call(2, "record_fact")], 500) == ""


def test_what_is_still_in_view_has_no_line() -> None:
    assert [each.number for each in out_of_view([call(1), call(2), call(3)], ["r2"])] == [1, 3]


def test_what_does_not_fit_says_how_much_there_is_and_what_opens_it() -> None:
    known = Known("claims", [f"- Claim {n}" for n in range(200)], "claims")
    text = fitted(known, 100)
    assert text_tokens(text) <= 100
    assert "claims" in text
    assert fitted(Known("claims", ["- One"], "claims"), 100) == "- One"
    assert "- Claim 199" in text, "the newest"
    assert "- Claim 0\n" not in text


def test_what_only_a_person_can_change_is_no_decision_for_the_agent() -> None:
    fewer = decision(1)
    fewer.text = f"Small model {wording.FEWER_TOOLS}"
    assert len(wording.decisions([fewer, decision(2)])) == 1


def decision(number: int) -> DecisionRow:
    at = datetime(2026, 12, 30, tzinfo=UTC) + timedelta(minutes=number)
    return DecisionRow(job_id="job_1", text=f"Decision {number}", rationale="", by="agent", at=at)


def action(number: int, status: ActionStatus) -> ActionRow:
    return ActionRow(
        id=f"act_{number}",
        job_id="job_1",
        tool="propose_email",
        verb=Verb.SHARE,
        canonical=b"",
        fingerprint="",
        proposed_at=datetime(2026, 12, 30, tzinfo=UTC),
        title=f"Email {number}",
        destination="a@b.example",
        status=status,
    )


def test_a_refusal_is_told_with_its_reason() -> None:
    """The next round does not have the moment at which it was refused."""
    refused = action(1, ActionStatus.DENIED)
    refused.decided_by, refused.guidance = "Ann", "Nothing goes to the\npress from here."
    [line] = wording.actions([refused])
    assert line == (
        "- Email 1 to a@b.example: denied. Ann said: Nothing goes to the press from here."
    )
    refused.decided_by, refused.guidance = BY_LIMITS, "The organisation does not permit it."
    assert wording.actions([refused]) == ["- Email 1 to a@b.example: denied"]


def test_an_open_proposal_stays_however_many_are_settled() -> None:
    rows = [action(number, ActionStatus.CONFIRMED) for number in range(1, 101)]
    rows.insert(3, action(0, ActionStatus.PROPOSED))
    lines = wording.actions(rows)
    assert "Email 0" in fitted(Known("actions", lines, "actions"), 100)
