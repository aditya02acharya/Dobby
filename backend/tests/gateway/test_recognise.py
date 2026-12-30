"""Pasted secrets, judged by their form. None of these is real."""

import json

import pytest

from dobby.gateway.recognise import recognise

LONG = "a1B2" * 12
PARTS = ["region", "secret_access_key"]


@pytest.mark.parametrize(
    ("text", "preset", "method", "needs"),
    [
        (f"sk-ant-api03-{LONG}", "anthropic", "key", []),
        (f"sk-or-v1-{LONG}", "openrouter", "key", []),
        (f"  sk-proj-{LONG}\n", "openai", "key", []),
        ("AIza" + "x" * 35, "gemini", "key", []),
        (f"AQ.{LONG}", "gemini", "key", []),
        (f"ABSK{LONG}==", "bedrock", "key", ["region"]),
        ("bedrock-api-key-YmVkcm9jay5hbWF6b25hd3MuY29t", "bedrock", "key", ["region"]),
        ("AKIAABCDEFGHIJKLMNOP", "bedrock", "aws", ["region", "secret_access_key"]),
        ("ASIAABCDEFGHIJKLMNOP", "bedrock", "aws", [*PARTS, "session_token"]),
        ("abc8Q~" + "x" * 34, None, "entra", ["base_url", "tenant_id", "client_id", "scope"]),
        (f"OPENROUTER_API_KEY=sk-or-v1-{LONG}", "openrouter", "key", []),
        (f'export ANTHROPIC_API_KEY="sk-ant-api03-{LONG}"', "anthropic", "key", []),
    ],
)  # fmt: skip
def test_known_forms(text: str, preset: str | None, method: str, needs: list[str]) -> None:
    guess = recognise(text)
    assert (guess.preset, guess.method, guess.needs) == (preset, method, needs)
    assert LONG not in guess.model_dump_json()


@pytest.mark.parametrize(
    "text", [f"sk-{LONG}", LONG, "", "hello world", "0123456789abcdef" * 2, "sk-", "{", "[1]"]
)
def test_otherwise_it_says_so(text: str) -> None:
    guess = recognise(text)
    assert (guess.preset, guess.method, guess.kind) == (None, None, "unknown")


@pytest.mark.parametrize(
    ("text", "warning"),
    [
        ("sk-ant-admin01-abc", "cannot call models"),
        ("sk-ant-oat01-abc", "personal sign-in"),
        ("sk-admin-abc", "cannot call models"),
        ("bedrock-api-key-abc", "12 hours"),
        ("eyJhbGciOi.eyJpc3Mi.c2ln", "Access tokens end"),
        ("ya29.a0Af-abc", "Access tokens end"),
    ],
)
def test_what_will_not_work_for_long_is_said(text: str, warning: str) -> None:
    assert warning in recognise(text).warning


@pytest.mark.parametrize("text", ["sk-ant-admin01-abc", "sk-ant-oat01-abc", "sk-admin-abc"])
def test_a_key_that_cannot_call_models_leaves_a_key_to_be_entered(text: str) -> None:
    assert recognise(text).needs == ["api_key"]


def test_a_service_account_says_which_project() -> None:
    content = {
        "type": "service_account",
        "project_id": "my-project",
        "client_email": "dobby@my-project.iam.gserviceaccount.com",
        "private_key": "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n",
    }
    guess = recognise(json.dumps(content))
    assert (guess.preset, guess.method, guess.needs) == ("vertex", "google", [])
    assert guess.found["project"] == "my-project"
    assert "secret" not in guess.model_dump_json()
    own = recognise('{"type": "authorized_user", "refresh_token": "1//x"}')
    assert (own.preset, own.method) == ("vertex", None)
    assert "service account" in own.warning


def test_a_whole_set_of_aws_lines() -> None:
    guess = recognise(
        "AWS_ACCESS_KEY_ID=ASIAABCDEFGHIJKLMNOP\nAWS_SECRET_ACCESS_KEY=abc/def+ghi\n"
        "AWS_SESSION_TOKEN=IQoJb3==\nAWS_REGION=eu-west-1"
    )
    assert guess.needs == []
    assert guess.found == {"access_key_id": "ASIAABCDEFGHIJKLMNOP", "region": "eu-west-1"}
