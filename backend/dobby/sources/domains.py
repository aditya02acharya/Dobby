"""A job's own rules about which sites it may use."""

from collections.abc import Iterable

from dobby.contract import EffectiveLimits, SourceMode

from .addresses import BadAddress, read_target


def refusal(url: str, limits: EffectiveLimits) -> str:
    """Why the limits rule this address out, or ""."""
    if limits.source_mode == SourceMode.SUPPLIED_ONLY:
        return "This job uses supplied documents only, so nothing is read from the web."
    try:
        host = read_target(url).host
    except BadAddress as error:
        return str(error)
    if belongs_to(host, limits.blocked_domains):
        return f"{host} is on the list of blocked sites."
    if limits.allowed_domains and not belongs_to(host, limits.allowed_domains):
        allowed = ", ".join(limits.allowed_domains)
        return f"{host} is not among the sites this job may use: {allowed}."
    return ""


def belongs_to(host: str, domains: Iterable[str]) -> bool:
    """`example.com` covers itself and everything below it, but not `badexample.com`."""
    return any(
        host == domain or host.endswith(f".{domain}") for domain in map(plain_domain, domains)
    )


def plain_domain(domain: str) -> str:
    """People write `https://www.example.com/`, `*.example.com` and `Example.com` alike."""
    written = domain.strip().lower()
    host = written.partition("://")[2] or written
    host = host.partition("/")[0].partition(":")[0].removeprefix("*.").removeprefix("www.")
    try:
        return read_target(f"http://{host}").host
    except BadAddress:
        return host
