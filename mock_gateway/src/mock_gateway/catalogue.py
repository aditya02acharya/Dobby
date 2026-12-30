"""Every model this gateway serves."""

from collections.abc import Iterable

from .errors import bad_request
from .model import Model
from .relay.models import relay_model, relay_models
from .scenarios import scripted_models
from .settings import Settings


class Catalogue:
    def __init__(self, settings: Settings, extra: Iterable[Model] = ()) -> None:
        self._models = {
            model.id: model
            for model in [*scripted_models(settings), *relay_models(settings), *extra]
        }

    def cards(self) -> list[dict[str, object]]:
        return [model.card() for model in self._models.values()]

    def find(self, model_id: str) -> Model:
        """Any relay name works, listed or not, so a worker can be added without a restart."""
        found = self._models.get(model_id) or relay_model(model_id)
        if found is None:
            raise bad_request(f"{model_id or '(empty)'} is not a valid model ID", "model")
        return found
