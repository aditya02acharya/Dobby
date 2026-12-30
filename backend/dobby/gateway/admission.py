"""Whether a call may be made at all. Decided before anything is sent."""

from dobby.budget.ledger import LimitsReader
from dobby.contract import Limits, SpendPurpose
from dobby.organisation.preferences import Preferences

from .errors import ModelNotAllowed
from .registry import KnownModel
from .transport import Connection


class Admission:
    def __init__(self, preferences: Preferences, limits: LimitsReader) -> None:
        self._preferences = preferences
        self._limits = limits

    async def limits_for(self, job_id: str | None) -> Limits:
        """Those of the job, or what the organisation wants everywhere."""
        if job_id is not None:
            return await self._limits.effective(job_id)
        policy = (await self._preferences.get()).organisation
        return Limits(
            allowed_models=policy.allowed_models, require_no_training=policy.require_no_training
        )


def check(model: KnownModel, connection: Connection, limits: Limits, purpose: SpendPurpose) -> None:
    """Raises ModelNotAllowed with the reason and the way out."""
    if not model.enabled and purpose != SpendPurpose.PROBE:
        raise ModelNotAllowed(f"{model.name} is turned off under Models. Choose another model.")
    if limits.allowed_models and model.ref not in limits.allowed_models:
        raise ModelNotAllowed(
            f"The limits that apply do not include {model.name}. Choose one of the allowed models, "
            "or ask an owner to allow it."
        )
    if limits.require_no_training and not keeps_from_training(connection):
        raise ModelNotAllowed(
            f"{connection.name} is not marked as keeping data out of training, and the limits "
            "that apply require it. Choose another gateway, or change its entry under Gateways "
            "if you know that it does."
        )


def keeps_from_training(connection: Connection) -> bool:
    """A gateway that routes providers is told with each request. Others need a promise."""
    return connection.no_training or connection.preset.routes_providers
