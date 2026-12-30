"""What can go wrong between asking a model and having an answer.

Callers need to tell these apart: some mean "wait", some "shorten the conversation", some "ask a
person", and one means "this can simply be sent again".
"""

from enum import StrEnum

from dobby.core.errors import DobbyError, Forbidden, Unavailable


class ModelError(DobbyError):
    """The gateway refused the request or gave no usable answer."""

    code = "model_error"
    status = 502


class ModelUnavailable(Unavailable):
    """Overloaded, rate limited or unreachable, also after waiting and trying again."""

    code = "model_unavailable"

    def __init__(self, message: str, *, retry_after: float | None = None, **detail: object) -> None:
        super().__init__(message, retry_after=retry_after, **detail)
        self.retry_after = retry_after  # seconds, when the gateway said


class ModelInterrupted(Unavailable):
    """The answer broke off. Nothing in it was acted on, so the same call can be sent again."""

    code = "model_interrupted"

    def __init__(self, message: str, *, partial: str = "", **detail: object) -> None:
        super().__init__(message, **detail)
        self.partial = partial


class KeyRejected(ModelError):
    code = "key_rejected"


class GatewayAddressRefused(ModelError):
    """The gateway's name leads to where no gateway may be, so nothing was sent."""

    code = "gateway_address_refused"


class ClientNotAllowed(ModelError):
    """The gateway admits only programs it has approved. The key may be fine."""

    code = "client_not_allowed"


class PaymentRequired(ModelError):
    """The account at the gateway has no credit left."""

    code = "payment_required"


class ContextOverflow(ModelError):
    """The conversation does not fit the model. Shorten it and ask again."""

    code = "context_overflow"


class ContentRefused(ModelError):
    """The provider's content policy rejected the request before the model answered."""

    code = "content_refused"


class NoPrivateProvider(ModelError):
    """No provider of this model accepts the privacy terms that apply."""

    code = "no_private_provider"


class ImagesUnsupported(ModelError):
    code = "images_unsupported"


class ModelNotAllowed(Forbidden):
    """A limit of the organisation, the job or the key at the gateway rules this model out."""

    code = "model_not_allowed"


class InvalidAnswer(ModelError):
    """A structured answer that did not fit its schema, also after one repair.

    `reason` is "invalid", or the finish of a turn that was no answer: "length", "refusal" or
    "content_filter".
    """

    code = "invalid_answer"

    def __init__(self, message: str, *, reason: str = "invalid", text: str = "") -> None:
        super().__init__(message, reason=reason)
        self.reason = reason
        self.text = text


class Feature(StrEnum):
    """Parts of a request that some models or gateways reject."""

    TOOLS = "tools"
    TOOL_CHOICE = "tool_choice"
    PARALLEL_TOOLS = "parallel_tools"
    SCHEMA = "structured_output"
    JSON_MODE = "json_mode"
    CHAT = "chat"  # this request must go to the Responses API
    RESPONSES = "responses"  # the gateway has no Responses API
    MAX_TOKENS = "max_tokens"  # wants "max_completion_tokens"
    MAX_COMPLETION_TOKENS = "max_completion_tokens"  # wants "max_tokens"
    OUTPUT_SIZE = "output_size"  # allows fewer tokens in an answer than were asked for
    CREDIT = "credit"  # what is left at the gateway pays only for a shorter answer
    CONTEXT = "context_tokens"  # the answer that was asked for does not fit beside the question
    TEMPERATURE = "temperature"
    REASONING = "reasoning"
    STREAM_USAGE = "stream_usage"
    VISION = "vision"
    THOUGHTS = "returned_thoughts"  # earlier thinking that does not fit the conversation any more
