"""Turning a failure that nobody could work around into an error with plain words."""

import re

from .addresses import in_container, is_loopback, through_docker_host
from .errors import (
    ClientNotAllowed,
    ContentRefused,
    ContextOverflow,
    KeyRejected,
    ModelError,
    ModelInterrupted,
    ModelNotAllowed,
    ModelUnavailable,
    NoPrivateProvider,
    PaymentRequired,
)
from .failures import NO_CREDIT, RequestFailed, quote
from .sign_in.base import KeySignIn, Refusal

_WRONG_CLIENT = re.compile(r"unauthori[sz]ed.client|client.{0,20}not.(allowed|supported|approved)")
_TOO_LONG = re.compile(
    r"context_length_exceeded|context.(length|window|size)|too many (input )?tokens"
    r"|prompt is too long|input is too long|reduce the length|maximum.{0,20}tokens.{0,30}exceed"
)
# Some say 400 or 403 to a credential they do not know.
_WRONG_CREDENTIAL = re.compile(
    r"(api.?key|x-api-key).{0,20}(not.valid|invalid|incorrect|expired)|api_key_invalid"
    r"|(invalid|incorrect).{0,10}api.?key"
    r"|expiredtoken|security token.{0,40}(expired|invalid)|unrecognizedclient|invalidsignature"
    r"|signature we calculated|signature expired|invalidclienttokenid"
)
# Azure API Management. Azure itself says "invalid subscription key" to a wrong key of its own.
_NO_SUBSCRIPTION = re.compile(r"missing subscription key")
_NO_DEPLOYMENT = re.compile(r"deploymentnotfound|api deployment for this resource does not exist")
_POLICY = re.compile(
    r"content_policy|content_filter|content.(management.)?policy|content.blocked|moderation"
    r"|flagged|safety.system"
)
_NO_PROVIDER = re.compile(
    r"no (endpoints|providers?|allowed providers).{0,60}(data.policy|privacy)"
)


def explain(
    failure: RequestFailed,
    *,
    gateway: str,
    base_url: str,
    model: str = "",
    refusal: Refusal | None = None,
) -> Exception:
    """The error to raise for a failure nobody could work around."""
    if own := failure.as_error():
        return own
    refusal = refusal or KeySignIn("key").refusal(gateway)
    said = f'{gateway} says: "{quote(failure.message)}"'
    text, status = failure.text, failure.status
    if status in (400, 401, 403) and _WRONG_CLIENT.search(text):
        return ClientNotAllowed(
            f"{gateway} admits only programs it has approved, and it refused Dobby. Your key may "
            f"be fine. Ask {gateway} to admit Dobby, or use another gateway. {said}"
        )
    if status == 402 or NO_CREDIT.search(text):
        return PaymentRequired(f"The account at {gateway} has no credit left. Top it up. {said}")
    if failure.is_too_large or (_TOO_LONG.search(text) and status in (200, 400, 422, 500)):
        return ContextOverflow(f"The conversation is too long for {model}. {said}")
    if _NO_PROVIDER.search(text):
        return NoPrivateProvider(
            f"No provider of {model} accepts the privacy terms that apply here. Choose another "
            f"model, or ask an owner to change the terms. {said}"
        )
    if _POLICY.search(text):
        return ContentRefused(f"The provider's content policy rejected the request. {said}")
    if refused := _refused(failure, refusal, gateway, model, said):
        return refused
    if failure.unreachable:
        return ModelUnavailable(_unreachable(failure, gateway, base_url))
    if failure.started:
        return ModelInterrupted(
            f"The answer from {model} broke off. {said}", partial=failure.partial
        )
    if failure.is_passing:
        wait = failure.retry_after
        return ModelUnavailable(f"{model or gateway} is not available. {said}", retry_after=wait)
    if status == 404 and not model:
        return ModelError(f"Nothing answers at {base_url}. Check the address. {said}")
    return ModelError(f"{model or gateway} cannot answer this request. {said}")


def _refused(
    failure: RequestFailed, refusal: Refusal, gateway: str, model: str, said: str
) -> Exception | None:
    """The gateway does not know who is calling, or knows and says no."""
    text, status = failure.text, failure.status
    if status == 401 and _NO_SUBSCRIPTION.search(text):
        return KeyRejected(
            f"{gateway} wants a subscription key besides the sign-in. Enter it as a secret header, "
            f"mostly Ocp-Apim-Subscription-Key. {said}"
        )
    if status == 401 or (status in (400, 403) and _WRONG_CREDENTIAL.search(text)):
        return KeyRejected(f"{refusal.unknown} {said}")
    if status == 403 and model:
        return ModelNotAllowed(f"{refusal.forbidden} {model}. {said}")
    if status == 403:
        return KeyRejected(f"{refusal.forbidden} its list of models. {said}")
    if _NO_DEPLOYMENT.search(text):
        return ModelError(
            f"{gateway} has no deployment named “{model}”. There a model's name is the one you "
            f"gave its deployment. {said}"
        )
    return None


def _unreachable(failure: RequestFailed, gateway: str, base_url: str) -> str:
    message = f"Dobby cannot reach {gateway} at {base_url} ({failure.message})."
    if is_loopback(base_url) and in_container():
        return (
            f"{message} Dobby runs in a container, where this address means the container itself. "
            f"For a server on your computer, use {through_docker_host(base_url)}."
        )
    return f"{message} Check the address, and that the server is running and accepts connections."
