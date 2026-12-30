"""Whether the model that answered is the one that was asked."""

import re

_DATE = re.compile(r"[-@:_](20\d{2}-?\d{2}-?\d{2}|\d{4})$")
# "eu.anthropic.claude-opus-4-20260101-v1": where it runs, the maker, and a version of its own.
_BEDROCK = re.compile(r"(?:(?:[a-z]{2,6}|us-gov)\.)?[a-z][a-z0-9]*\.(?=[a-z])(.+?)(?:-v\d+)?")


def is_same_model(asked: str, served: str) -> bool:
    """Gateways add a date, drop the maker's name or the variant, and change the case."""
    if not served:
        return True  # nobody said otherwise
    return _core(asked) == _core(served)


def _core(model_id: str) -> str:
    name = model_id.lower().rsplit("/", 1)[-1].partition(":")[0]
    if long_form := _BEDROCK.fullmatch(name):
        name = long_form[1]
    name = _DATE.sub("", name.removesuffix("-latest"))
    return name.replace(".", "-")
