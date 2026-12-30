"""Working with colours, which are written as in Office files: "0B3C49"."""


def mixed(one: str, other: str, share: float) -> str:
    """`share` of the first and the rest of the second."""
    pairs = zip(parts_of(one), parts_of(other), strict=True)
    return "".join(f"{round(a * share + b * (1 - share)):02X}" for a, b in pairs)


def contrast(one: str, other: str) -> float:
    """From 1 to 21, as WCAG 2 defines it."""
    return ratio(light(parts_of(one)), light(parts_of(other)))


def ratio(one: float, other: float) -> float:
    return (max(one, other) + 0.05) / (min(one, other) + 0.05)


def light(colour: tuple[int, int, int]) -> float:
    """Relative luminance, from 0 to 1."""
    red, green, blue = (linear(each / 255) for each in colour)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def linear(level: float) -> float:
    """How much light a level of a colour gives. A screen makes less of it than the number says."""
    return level / 12.92 if level <= 0.04045 else ((level + 0.055) / 1.055) ** 2.4


def level(linear_light: float) -> float:
    """The other way round."""
    if linear_light <= 0.0031308:
        return linear_light * 12.92
    return 1.055 * linear_light ** (1 / 2.4) - 0.055


def parts_of(value: str) -> tuple[int, int, int]:
    return int(value[:2], 16), int(value[2:4], 16), int(value[4:6], 16)
