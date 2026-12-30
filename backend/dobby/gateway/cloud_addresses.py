"""Addresses of the clouds, which people copy in many forms, turned into the one that works."""

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit, urlunsplit

from dobby.core.errors import Invalid

from .addresses import host_of, normalise
from .preset import Preset
from .presets import CUSTOM, preset_named
from .sign_in.aws import service_and_region

_AZURE = re.compile(r"[\w-]+\.(openai|services\.ai|cognitiveservices)\.azure\.(com|us|cn)")
_DEPLOYMENT = re.compile(r"/deployments/([^/]+)")
_NOT_A_RESOURCE = re.compile(r"[\w-]+\.api\.cognitive\.microsoft\.com|(ai|oai|portal)\.azure\.com")
_VERTEX = re.compile(
    r"([a-z0-9-]+-)?aiplatform\.googleapis\.com|aiplatform\.(us|eu)\.rep\.googleapis\.com"
)
_CONTINENT = re.compile(r"://(us|eu)-aiplatform\.googleapis\.com")
_IN_PROJECT = re.compile(r"/projects/([^/]+)/locations/([^/]+)")
_PLACE = re.compile(r"[a-z0-9][a-z0-9:.-]*")  # project ids of old companies hold a domain
_OWN_FORMAT = ("anthropic", "gemini")  # their hosts do not work as just any gateway


@dataclass(frozen=True)
class Settled:
    preset: Preset
    base_url: str
    model_id: str = ""  # a deployment that the address named


def settle(preset_key: str, pasted: str, place: dict[str, str]) -> Settled:
    """The kind of gateway and its address, from what a person chose, pasted and filled in.

    Raises Invalid with what is missing.
    """
    preset = preset_named(preset_key)
    if not pasted.strip():
        return Settled(preset, normalise(_filled(preset, place)))
    base_url = normalise(pasted)
    parts = urlsplit(base_url)
    host = parts.hostname or ""

    def at(path: str) -> str:
        return urlunsplit((parts.scheme, parts.netloc, path, "", ""))

    if _AZURE.fullmatch(host):
        named = _DEPLOYMENT.search(parts.path)
        model_id = unquote(named[1]) if named else ""
        return Settled(preset_named("azure"), at("/openai/v1"), model_id)
    if _NOT_A_RESOURCE.fullmatch(host):
        raise Invalid(
            "This address belongs to a region or a web page of Azure and not to your resource. "
            f"Copy the resource's endpoint, such as {preset_named('azure').address_example}."
        )
    match service_and_region(base_url)[0]:
        case "bedrock-mantle":
            return Settled(preset_named("bedrock"), at("/v1"))
        case "bedrock":
            return Settled(preset_named("bedrock-runtime"), at("/openai/v1"))
    if _VERTEX.fullmatch(host):
        found = _IN_PROJECT.search(parts.path)
        if not found:
            raise Invalid(
                "This address does not say which project and location to use. Leave it empty and "
                "fill in both, or paste one with /projects/…/locations/… in it."
            )
        path = f"/v1/projects/{found[1]}/locations/{found[2]}/endpoints/openapi"
        return Settled(preset_named("vertex"), at(path))
    if preset.key == CUSTOM:
        for key in _OWN_FORMAT:
            if host == host_of(preset_named(key).base_url):
                return Settled(preset_named(key), base_url)
    return Settled(preset, base_url)


def _filled(preset: Preset, place: dict[str, str]) -> str:
    if not preset.base_url:
        example = f", such as {preset.address_example}" if preset.address_example else ""
        raise Invalid(f"Enter the address of {preset.name}{example}.")
    values = {}
    for field in preset.fields:
        value = place.get(field.name, "").strip().lower() or field.default
        if not _PLACE.fullmatch(value):
            raise Invalid(f'{preset.name} needs the {field.label}, such as "{field.example}".')
        values[field.name] = value
    address = preset.public().base_url.format_map(values) if values else preset.public().base_url
    # The worldwide endpoint has no location in its name, and those of two continents have another.
    address = address.replace("://global-", "://")
    return _CONTINENT.sub(r"://aiplatform.\1.rep.googleapis.com", address)
