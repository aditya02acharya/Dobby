"""What a pasted secret seems to be.

By its form alone. Nobody is asked, because that would mean to send it to somebody who may not be
the one it belongs to. Only forms are used that a provider or a public secret scanner documents;
everything else is "not sure", and the person says whose it is.
"""

import json
import re
from dataclasses import dataclass

from dobby.contract import SecretGuess, SignInMethod

_KEY = SignInMethod.KEY


@dataclass(frozen=True)
class _Shape:
    pattern: re.Pattern[str]
    kind: str
    preset: str | None = None
    method: SignInMethod | None = _KEY
    needs: tuple[str, ...] = ()
    warning: str = ""


def _starts(*beginnings: str) -> re.Pattern[str]:
    return re.compile(rf"(?:{'|'.join(map(re.escape, beginnings))})\S+")


# The first that fits counts, so the more exact ones come first.
_SHAPES = (
    _Shape(
        _starts("sk-ant-admin"),
        "an Anthropic admin key",
        "anthropic",
        needs=("api_key",),
        warning="An admin key manages an organisation and cannot call models. Create an ordinary "
        "API key in the Claude Console.",
    ),
    _Shape(
        _starts("sk-ant-oat"),
        "a sign-in token of Claude Code",
        "anthropic",
        needs=("api_key",),
        warning="This belongs to a personal sign-in and ends by itself. Create an API key in the "
        "Claude Console.",
    ),
    _Shape(_starts("sk-ant-"), "an Anthropic API key", "anthropic"),
    _Shape(_starts("sk-or-"), "an OpenRouter API key", "openrouter"),
    _Shape(
        _starts("sk-admin-"),
        "an OpenAI admin key",
        "openai",
        needs=("api_key",),
        warning="An admin key manages an organisation and cannot call models. Create a project "
        "API key.",
    ),
    _Shape(_starts("sk-proj-", "sk-svcacct-"), "an OpenAI API key", "openai"),
    _Shape(re.compile(r"sk-\w{20}T3BlbkFJ\w{20}"), "an OpenAI API key", "openai"),
    _Shape(
        re.compile(r"AIza[\w-]{35}"),
        "a Google API key",
        "gemini",
        warning="Keys for other Google services, such as Maps, look the same. It has to be one "
        "from Google AI Studio.",
    ),
    _Shape(
        re.compile(r"AQ\.[\w-]{20,}"),
        "a Google API key of the newer kind",
        "gemini",
        warning="People report that some of these are refused by the address Dobby uses. The test "
        "will show it.",
    ),
    _Shape(
        re.compile(r"ABSK[A-Za-z0-9+/]{40,}={0,2}"),
        "an Amazon Bedrock API key",
        "bedrock",
        needs=("region",),
    ),
    _Shape(
        _starts("bedrock-api-key-"),
        "a short-term Amazon Bedrock API key",
        "bedrock",
        needs=("region",),
        warning="It ends after 12 hours at the latest, and works only in the region where it was "
        "made. For work that lasts longer, use an IAM access key or a long-term key.",
    ),
    _Shape(
        re.compile(r"AKIA[A-Z0-9]{16}"),
        "an AWS access key id",
        "bedrock",
        SignInMethod.AWS,
        ("region", "secret_access_key"),
        "This is the first of two parts. The secret access key belongs to it.",
    ),
    _Shape(
        re.compile(r"ASIA[A-Z0-9]{16}"),
        "a temporary AWS access key id",
        "bedrock",
        SignInMethod.AWS,
        ("region", "secret_access_key", "session_token"),
        "Temporary keys end within hours. Dobby cannot renew them.",
    ),
    _Shape(
        re.compile(r"[\w~.]{3}\dQ~[\w~.-]{31,34}"),
        "a client secret of Microsoft Entra ID",
        None,
        SignInMethod.ENTRA,
        ("base_url", "tenant_id", "client_id", "scope"),
    ),
    _Shape(
        re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*|ya29\.[\w.-]+"),
        "an access token",
        None,
        None,
        warning="Access tokens end, mostly within the hour. Let Dobby fetch and renew them: sign "
        "in with Microsoft Entra ID, a service account or another OAuth server.",
    ),
)
_NOT_SURE = "Not sure whose this is. Choose the service it belongs to."
_ASSIGNMENT = re.compile(r"(?:export\s+)?([A-Za-z_]\w*)\s*[=:]\s*[\"']?([^\"'\s]+)[\"']?")


def recognise(text: str) -> SecretGuess:
    """Holds nothing of a secret, so the answer may be shown and logged."""
    text = text.strip()
    if text.startswith("{"):
        return _json(text)
    if "-----BEGIN " in text:
        return SecretGuess(
            method=SignInMethod.ENTRA if "PRIVATE KEY" in text else None,
            kind="a certificate or private key",
            needs=["base_url", "tenant_id", "client_id", "scope"],
            message="This looks like a certificate or private key. With Microsoft Entra ID, one "
            "can take the place of a client secret.",
        )
    if (guess := _one(text)).kind != "unknown":
        return guess
    lines = map(_assigned, text.splitlines())
    if values := {match[1].lower(): match[2] for match in lines if match}:
        return _settings(values)
    return guess


def _assigned(line: str) -> re.Match[str] | None:
    """A line as in an .env file. A key itself may hold "=", but not after a mere name."""
    return _ASSIGNMENT.fullmatch(line.strip())


def _settings(values: dict[str, str]) -> SecretGuess:
    if key_id := values.get("aws_access_key_id"):
        guess = _one(key_id)
        needs = [name for name in guess.needs if f"aws_{name}" not in values]
        region = values.get("aws_region") or values.get("aws_default_region") or ""
        if region and "region" in needs:
            needs.remove("region")
        found = guess.found | ({"region": region} if region else {})
        return guess.model_copy(update={"needs": needs, "found": found})
    guesses = [_one(value) for value in values.values()]
    return next((guess for guess in guesses if guess.kind != "unknown"), guesses[0])


def _one(text: str) -> SecretGuess:
    shape = next((each for each in _SHAPES if each.pattern.fullmatch(text)), None)
    if shape is None:
        if text.lower().startswith(("http://", "https://")):
            said = "This is an address and not a key. Put it in the address field."
            return SecretGuess(kind="an address", message=said)
        return SecretGuess(kind="unknown", message=_NOT_SURE)
    return SecretGuess(
        preset=shape.preset,
        method=shape.method,
        kind=shape.kind,
        needs=list(shape.needs),
        found={"access_key_id": text} if shape.method == SignInMethod.AWS else {},
        message=f"This looks like {shape.kind}.",
        warning=shape.warning,
    )


def _json(text: str) -> SecretGuess:
    try:
        content = json.loads(text)
    except ValueError:
        content = None
    kind = content.get("type") if isinstance(content, dict) else None
    if not isinstance(content, dict) or kind not in ("service_account", "authorized_user"):
        said = "This is not a file that Dobby knows. A service account's file says so in “type”."
        return SecretGuess(kind="unknown", message=said)
    if kind == "authorized_user":
        return SecretGuess(
            preset="vertex",
            kind="a person's own sign-in to Google Cloud",
            needs=["service_account"],
            message="This looks like your own sign-in with gcloud.",
            warning="It cannot be used here. Dobby needs the JSON key of a service account.",
        )
    named = {"project": content.get("project_id"), "account": content.get("client_email")}
    found = {name: value for name, value in named.items() if isinstance(value, str)}
    return SecretGuess(
        preset="vertex",
        method=SignInMethod.GOOGLE,
        kind="the key of a Google Cloud service account",
        needs=[] if "project" in found else ["project"],
        found=found,
        message="This looks like the key of a Google Cloud service account.",
    )
