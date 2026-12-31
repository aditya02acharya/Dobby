"""Builds what talks to the web from the settings."""

import httpx2
from pydantic import SecretStr

from dobby.core.addresses import PrivateHosts, read_target
from dobby.core.clock import Clock
from dobby.core.config import Settings
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database

from .fetch import Fetcher
from .search.demonstration import Demonstration
from .search.keyed import Brave, Exa, Tavily
from .search.provider import Provider
from .search.search import Search
from .search.searxng import SearXNG
from .transport import GuardedTransport, Proxies

_SEARCH_SECONDS = 20  # SearXNG waits for several engines


def build_transport(settings: Settings, *, private_hosts: bool = True) -> GuardedTransport:
    """For every client that calls addresses found on the web or typed in by people.

    Without `private_hosts` it refuses even those that the settings allow.
    """
    proxies = Proxies(
        https=_proxy(settings.https_proxy),
        http=_proxy(settings.http_proxy),
        exceptions=settings.no_proxy,
    )
    return GuardedTransport(PrivateHosts.read(_named(settings) if private_hosts else []), proxies)


def build_connection_transport(settings: Settings) -> GuardedTransport:
    """For servers an owner entered by address: gateways, those that give tokens, and connected
    systems. They may be anywhere but where clouds hand out credentials."""
    proxies = Proxies(
        https=_proxy(settings.https_proxy),
        http=_proxy(settings.http_proxy),
        exceptions=settings.no_proxy,
    )
    return GuardedTransport(PrivateHosts.read([]), proxies, inside_too=True)


def _named(settings: Settings) -> list[str]:
    """Hosts in our own network that jobs may read."""
    if settings.demo_gateway_url is None:
        return settings.allowed_private_hosts
    demo = read_target(settings.demo_gateway_url)
    return [*settings.allowed_private_hosts, f"{demo.host}:{demo.port}"]


def _proxy(setting: SecretStr | None) -> str | None:
    """Many people leave out the scheme, as most programs allow: proxy.example:3128."""
    if setting is None:
        return None
    address = setting.get_secret_value()
    return address if "://" in address else f"http://{address}"


def build_fetcher(settings: Settings, clock: Clock) -> Fetcher:
    """The small invented web of the demonstration is inside too, and no secret."""
    private = PrivateHosts.read(settings.allowed_private_hosts)
    return Fetcher(build_transport(settings), clock, private_hosts=private)


def build_search(
    settings: Settings, clock: Clock, database: Database, preferences: Preferences
) -> Search:
    """Services with a key first, in this order, and our own SearXNG last."""
    providers: list[Provider] = []
    for service, key in (
        (Tavily, settings.tavily_api_key),
        (Exa, settings.exa_api_key),
        (Brave, settings.brave_api_key),
    ):
        if key is not None:
            client = httpx2.AsyncClient(
                transport=build_transport(settings), trust_env=False, timeout=_SEARCH_SECONDS
            )
            providers.append(service(client, key.get_secret_value()))
    if settings.searxng_url:
        # A neighbour in our own network, so neither the address check nor a proxy applies.
        neighbour = httpx2.AsyncClient(trust_env=False, timeout=_SEARCH_SECONDS)
        providers.append(SearXNG(neighbour, settings.searxng_url))
    demo = (
        Demonstration(settings.demo_gateway_url, database, preferences)
        if settings.demo_gateway_url
        else None
    )
    return Search(providers, clock, demo)
