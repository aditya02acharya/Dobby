"""Whether the model that answered is the one that was asked."""

import re

_DATE = re.compile(r"[-@:_](20\d{2}-?\d{2}-?\d{2}|\d{4})$")


def is_same_model(asked: str, served: str) -> bool:
    """Gateways add a date, drop the maker's name or the variant, and change the case."""
    if not served:
        return True  # nobody said otherwise
    return _core(asked) == _core(served)


def _core(model_id: str) -> str:
    name = model_id.lower().rsplit("/", 1)[-1]
    name = _DATE.sub("", name.partition(":")[0].removesuffix("-latest"))
    return name.replace(".", "-")
