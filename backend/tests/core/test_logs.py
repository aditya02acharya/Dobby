import json
import logging

import pytest

from dobby.core.logs import JsonFormatter, Redactor


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer abcdef.HIDDEN-0123",
        '{"api_key": "HIDDEN"}',
        "GET https://example.org/?api_key=HIDDEN&q=x",
        "Incorrect API key provided: sk-or-v1-HIDDEN",
        "could not connect to postgresql://dobby:HIDDEN@db/dobby",
        "a learned value: xyz-HIDDEN-xyz",
    ],
)
def test_credentials_are_removed(text: str):
    redactor = Redactor()
    redactor.learn("xyz-HIDDEN-xyz")
    assert "HIDDEN" not in redactor.clean(text)


def test_a_secret_inside_another_does_not_leave_the_rest_behind():
    redactor = Redactor()
    for secret in ("prefix", "prefix-and-HIDDEN", "and-HI"):
        redactor.learn(secret)
    assert redactor.clean("sent prefix-and-HIDDEN") == "sent [removed]"


def test_ordinary_text_is_left_alone():
    text = "A basic understanding of token limits; the secretary passed 3 checks."
    assert Redactor().clean(text) == text


def test_a_line_is_json_with_extra_fields_and_a_clean_trace():
    redactor = Redactor()
    redactor.learn("super-secret")
    logger = logging.getLogger("test")
    try:
        raise ValueError("bad key super-secret")
    except ValueError as error:
        record = logger.makeRecord(
            "test", logging.ERROR, "f", 1, "Failed %s", ("super-secret",),
            (type(error), error, error.__traceback__), extra={"job": "job_1"},
        )  # fmt: skip
    entry = json.loads(JsonFormatter(redactor).format(record))
    assert entry["job"] == "job_1"
    assert entry["level"] == "error"
    assert "ValueError" in entry["trace"]
    assert "super-secret" not in json.dumps(entry)
