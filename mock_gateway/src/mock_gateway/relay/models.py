"""Relay models: a person or another agent answers in place of a model."""

from ..model import Model
from ..settings import RELAY_NAME, RelayModel, Settings
from ..usage import Price

PREFIX = "relay/"


def relay_models(settings: Settings) -> list[Model]:
    return [_model(listed) for listed in settings.relay_models]


def relay_model(model_id: str) -> Model | None:
    name = model_id.removeprefix(PREFIX)
    if name == model_id or not RELAY_NAME.fullmatch(name):
        return None
    return _model(RelayModel(name))


def _model(listed: RelayModel) -> Model:
    return Model(
        id=f"{PREFIX}{listed.name}",
        name=f"Relay: {listed.name}",
        description="Answered by whoever runs the relay command.",
        respond=None,
        price=Price.per_million(listed.input_per_million, listed.output_per_million),
    )
