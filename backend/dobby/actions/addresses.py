"""Hosts and email addresses: one spelling for each, and what a person should notice about them."""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from urllib.parse import urlsplit

import idna
from rapidfuzz.distance import DamerauLevenshtein

from dobby.core.addresses import BadAddress, read_target
from dobby.core.domains import belongs_to, plain_domain
from dobby.core.errors import Invalid

_JAPANESE = frozenset({"Chinese", "Hiragana", "Katakana"})  # are written together


def canonical_host(host: str) -> str:
    """Lower case ASCII, as it is looked up: `Bücher.example.` becomes `xn--bcher-kva.example`."""
    written = f"[{host}]" if ":" in host and not host.startswith("[") else host
    try:
        return read_target(f"http://{written.strip()}/").host
    except BadAddress as error:
        raise Invalid(f'"{host}" is not a valid host name.') from error


def hosts_in(destination: str) -> list[str]:
    """The hosts that a destination names: of a URL, a host, or email addresses with commas."""
    if "://" in destination:
        return [canonical_host(urlsplit(destination).hostname or "")]
    places = (part.strip().rpartition("@")[2] for part in destination.split(","))
    return [canonical_host(place) for place in places if place]


def is_email(destination: str) -> bool:
    return "@" in destination and "://" not in destination


def places(destination: str) -> dict[str, str]:
    """Where it goes: every address of an email, or the one place. The key is for comparing,
    because Ann@ and ann@ reach the same person."""
    if not is_email(destination):
        return {destination: destination}
    written = (part.strip() for part in destination.split(","))
    return {each.casefold(): each for each in written}


def remarks(hosts: Iterable[str], own_domains: Sequence[str]) -> list[str]:
    """What a person might miss when reading these canonical hosts, most alarming first."""
    own = [plain_domain(domain) for domain in own_domains]
    alarming: list[str] = []
    others: list[str] = []
    for host in dict.fromkeys(hosts):
        if foreign := _foreign_letters(host):
            alarming.append(foreign)
        if own and not belongs_to(host, own):
            others.append(host)
            alarming += [
                f"{host} resembles your own {domain} but is not it"
                for domain in own
                if _resembles(host, domain)
            ]
    if others:
        outside = "outside your organisation"
        alarming.append(outside if len(others) == 1 else f"{outside}: {', '.join(others)}")
    return alarming


def _foreign_letters(host: str) -> str:
    if "xn--" not in host:
        return ""
    try:
        shown = idna.decode(host)
    except idna.IDNAError:
        return f"{host} is not a valid international name"
    # Each part counts by itself: a Cyrillic name below the Latin `.com` is nothing unusual.
    parts = [{_alphabet(each) for each in part if each.isalpha()} for part in shown.split(".")]
    for alphabets in parts:
        if len(alphabets) > 1 and not alphabets <= _JAPANESE:
            names = " and ".join(sorted(alphabets))
            return (
                f'{host} is displayed as "{shown}" and mixes {names} letters to look like another'
            )
    foreign = sorted(set().union(*parts) - {"Latin"})
    written = f", written in {' and '.join(foreign)} letters" if foreign else ""
    return f'{host} is displayed as "{shown}"{written}'


def _alphabet(character: str) -> str:
    """The first word of a character's Unicode name says which script it belongs to."""
    first = unicodedata.name(character, "unknown").split()[0].partition("-")[0]
    return "Chinese" if first == "CJK" else first.capitalize()


def _resembles(host: str, own: str) -> bool:
    """`examp1e.com` and `example.com.pay.net`, for `example.com`."""
    if re.search(rf"(^|[.-]){re.escape(own)}[.-]", host):
        return True
    registered = ".".join(host.split(".")[-own.count(".") - 1 :])
    return DamerauLevenshtein.distance(registered, own) <= (1 if len(own) < 10 else 2)
