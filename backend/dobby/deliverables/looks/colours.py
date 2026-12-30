"""Colours as a theme names them, worked out to what is seen."""

import colorsys
import re
from collections.abc import Mapping
from typing import Any

from dobby.deliverables.exports.shades import level, linear, parts_of

from .names import full, local

SLOTS = ("dk1", "lt1", "dk2", "lt2", *(f"accent{n}" for n in range(1, 7)), "hlink", "folHlink")
_HEX = re.compile(r"[0-9A-Fa-f]{6}")
_USUAL = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
_SYSTEM = {"windowText": "000000", "window": "FFFFFF"}


def theme_colours(theme: Any) -> dict[str, str]:
    """The slots of a theme with their values, such as "0B3C49"."""
    found = {}
    scheme = theme.find(f".//{full('a:clrScheme')}")
    for slot in scheme if scheme is not None else ():
        for node in slot:
            if local(node) == "srgbClr":
                shown = node.get("val", "")
            elif local(node) == "sysClr":
                shown = node.get("lastClr") or _SYSTEM.get(node.get("val", ""), "000000")
            else:
                continue
            if _HEX.fullmatch(shown):
                found[local(slot)] = shown.upper()
    return found


class Scheme:
    """The colours of a theme as one master uses them: which of them is the background, say."""

    def __init__(self, colours: Mapping[str, str], mapping: Any | None = None) -> None:
        self._colours = colours
        self._mapping = _USUAL | (dict(mapping.attrib) if mapping is not None else {})

    def named(self, name: str) -> str:
        """ "tx1" or "accent1". Empty when the theme does not say."""
        return self._colours.get(self._mapping.get(name, name), "")

    def fill(self, holder: Any | None) -> str:
        """The colour of a `solidFill` in `holder`. Empty for a picture, a gradient or nothing."""
        solid = holder.find(full("a:solidFill")) if holder is not None else None
        return self.colour(solid[0]) if solid is not None and len(solid) else ""

    def colour(self, node: Any) -> str:
        kind = local(node)
        if kind == "srgbClr":
            value = node.get("val", "")
        elif kind == "schemeClr":
            value = self.named(node.get("val", ""))
        elif kind == "sysClr":
            value = node.get("lastClr") or _SYSTEM.get(node.get("val", ""), "")
        else:
            return ""
        return _changed(value.upper(), node) if _HEX.fullmatch(value) else ""


def _changed(value: str, node: Any) -> str:
    """With the changes that Office lets a colour have, such as "a quarter darker"."""
    red, green, blue = (each / 255 for each in parts_of(value))
    for change in node:
        amount = int(change.get("val", "100000")) / 100_000
        hue, light, strength = colorsys.rgb_to_hls(red, green, blue)
        match local(change):
            case "lumMod":
                red, green, blue = colorsys.hls_to_rgb(hue, light * amount, strength)
            case "lumOff":
                red, green, blue = colorsys.hls_to_rgb(hue, min(1, light + amount), strength)
            case "shade":  # Office reckons these two with light: black with a tint of 75 % is grey
                red, green, blue = (level(linear(each) * amount) for each in (red, green, blue))
            case "tint":
                red, green, blue = (
                    level(1 - (1 - linear(each)) * amount) for each in (red, green, blue)
                )
    return "".join(f"{round(min(1, max(0, each)) * 255):02X}" for each in (red, green, blue))
