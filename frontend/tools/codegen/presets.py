"""Prints what the server offers under "Add a gateway", as it says it from inside a container."""

import json
import sys

from dobby.gateway.addresses import is_loopback, through_docker_host
from dobby.gateway.presets import PRESETS

offered = [preset.public() for preset in PRESETS.values()]
json.dump(
    [
        each.model_dump(mode="json")
        | ({"base_url": through_docker_host(each.base_url)} if is_loopback(each.base_url) else {})
        for each in offered
    ],
    sys.stdout,
    indent=2,
    ensure_ascii=False,
)
