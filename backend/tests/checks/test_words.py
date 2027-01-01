"""How an outcome puts what the records say."""

import pytest

from dobby.checks.words import effect, ended, every, quoted
from dobby.contract import Verb
from dobby.store.tables import ActionRow
from tests.support.rows import MOMENT


def _action(title: str, destination: str) -> ActionRow:
    return ActionRow(
        job_id="job_1",
        tool="send_email",
        verb=Verb.SHARE,
        title=title,
        destination=destination,
        canonical=b"",
        fingerprint="",
        proposed_at=MOMENT,
    )


@pytest.mark.parametrize(
    ("title", "destination", "words"),
    [
        (
            "Email “Offer” to b@example.com",
            "b@example.com",
            "“Email ‘Offer’” to b@example.com",
        ),
        (
            "Email “Offer” to b@example.com and 1 more",
            "b@example.com, c@example.com",
            "“Email ‘Offer’” to b@example.com, c@example.com",
        ),
        (
            "POST request to api.example.com",
            "https://api.example.com/orders",
            "“POST request” to https://api.example.com/orders",
        ),
        (
            "Email “Offer” to b@example.com, once more",
            "b@example.com",
            "“Email ‘Offer’, once more” to b@example.com",
        ),
        ("Offer", "b@example.com", "“Offer” to b@example.com"),
        ("Move it to lane", "harrow-lane", "“Move it to lane” to harrow-lane"),
        ("Tidy up", "", "Tidy up"),
    ],
)
def test_an_action_names_its_address_once(title: str, destination: str, words: str) -> None:
    assert effect(_action(title, destination)) == words


def test_quotations_inside_quotations_and_their_ends() -> None:
    assert quoted('He said "no" to “us”.') == "“He said ‘no’ to ‘us’.”"
    assert ended(f"It says {quoted('Send it.')}") == "It says “Send it.”"
    assert ended(f"It says {quoted('Send it')}") == "It says “Send it”."


def test_one_of_a_kind_is_not_called_all_of_them() -> None:
    assert every(3, "claim", one="is", many="are") == "All 3 claims are"
    assert every(1, "claim", one="is", many="are") == "The one claim is"
