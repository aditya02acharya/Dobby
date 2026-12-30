"""Typefaces that the sandbox has, or for which it has another one with the same widths.

With these, lines break in the preview where they break for whoever opens the file. The list
follows the packages in `sandbox/Dockerfile`.
"""

_THERE = frozenset(
    {
        "arial",
        "arial narrow",
        "caladea",
        "calibri",
        "cambria",
        "carlito",
        "courier new",
        "dejavu sans",
        "dejavu sans mono",
        "dejavu serif",
        "helvetica",
        "inter",
        "lato",
        "liberation mono",
        "liberation sans",
        "liberation sans narrow",
        "liberation serif",
        "noto sans",
        "noto sans mono",
        "noto serif",
        "open sans",
        "roboto",
        "times",
        "times new roman",
    }
)
_WEIGHTS = frozenset({"black", "bold", "light", "medium", "semibold", "thin"})
_IN_EVERY_WEIGHT = frozenset({"inter", "lato", "open sans", "roboto"})


def is_there(face: str) -> bool:
    name = face.casefold().strip()
    family, _, weight = name.rpartition(" ")
    return name in _THERE or (family in _IN_EVERY_WEIGHT and weight in _WEIGHTS)
