"""What is known about one kind of gateway: data, from which the code chooses how to speak to it."""

from dataclasses import dataclass
from enum import StrEnum

from dobby.contract import GatewayPreset, PresetField, SignInMethod

from .addresses import for_this_machine


@dataclass(frozen=True)
class Helpers:
    """Models to begin with beside `first_model`, when nobody has chosen any."""

    reviewer: str
    small: str


class Listing(StrEnum):
    """What a gateway's list of models is good for."""

    MODELS = "models"
    ONLY_A_TEST = "only_a_test"  # it lists what could be had and not what the person has
    NONE = "none"


@dataclass(frozen=True)
class Route:
    """Models that are spoken to in another format or at another path of the same host."""

    starts: tuple[str, ...]  # how their names begin
    wire: str = "chat"
    path: str = ""  # empty: where the wire is usually served


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    base_url: str  # may have {names} that the person fills in; see `fields`
    needs_key: bool = True
    note: str = ""
    warning: str = ""
    first_model: str = ""  # the one to start with, where a gateway has an obvious one
    address_example: str = ""
    fields: tuple[PresetField, ...] = ()
    privacy: str = ""
    may_train: bool = False  # its usual terms allow it to learn from what is sent

    sign_ins: tuple[SignInMethod, ...] = (SignInMethod.KEY,)
    key_header: str = ""  # empty: a key is sent as a bearer token
    aws_service: str = ""  # for signatures, when the address does not tell
    headers: tuple[tuple[str, str], ...] = ()  # sent with every request

    wire: str = "chat"
    routes: tuple[Route, ...] = ()  # the first that fits counts
    paths: tuple[tuple[str, str], ...] = ()  # where a wire is served, unless at the usual path
    listing: Listing = Listing.MODELS
    list_query: str = ""
    id_prefix: str = ""  # that the list puts before the names, and requests do not need
    maker: str = ""  # of all its models, where one company makes and serves them

    is_local: bool = False  # runs on the person's own machines, so a call costs them nothing
    price_lists: tuple[str, ...] = ()  # its names in the public price list, if it has no prices
    price_prefix: str = ""  # that its model names have and the price list's do not
    routes_providers: bool = False  # understands OpenRouter's `provider`, `reasoning` and caching
    output_field: str = "max_tokens"
    cache_key_field: str = ""  # keeps the calls of one conversation on one cache
    streams_arguments: bool = False  # Messages API: understands `eager_input_streaming`
    wants_signatures: bool = False  # refuses tool calls without the thought they came with
    helpers: Helpers | None = None

    def public(self) -> GatewayPreset:
        return GatewayPreset(
            key=self.key,
            name=self.name,
            base_url=for_this_machine(self.base_url),
            address_example=self.address_example,
            needs_key=self.needs_key,
            sign_ins=list(self.sign_ins),
            fields=list(self.fields),
            lists_models=self.listing == Listing.MODELS,
            privacy=self.privacy,
            may_train=self.may_train,
            note=self.note,
            warning=self.warning,
            suggested_model=self.first_model,
            asked_each_time=self.routes_providers,
            on_own_machine=self.is_local,
        )

    def wire_of(self, model_id: str) -> str:
        """The format a model understands, as far as its name tells."""
        route = self._route(model_id)
        return route.wire if route else self.wire

    def path_of(self, model_id: str, wire: str) -> str:
        """Where on the host it is served, or nothing when that is where all are."""
        route = self._route(model_id)
        if route and route.path and wire != "messages":
            return route.path
        return dict(self.paths).get(wire, "")

    def _route(self, model_id: str) -> Route | None:
        return next((route for route in self.routes if model_id.startswith(route.starts)), None)
