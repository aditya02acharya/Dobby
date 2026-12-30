"""One byte representation for each value, so that equal values have equal hashes."""

import hashlib
import json
from collections.abc import Set as AbstractSet
from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePath
from typing import Any

from pydantic import BaseModel, SecretStr


def _encode(value: object) -> Any:
    match value:
        case SecretStr():
            raise TypeError("A secret must not be written as JSON")
        case BaseModel():
            return value.model_dump(mode="json")
        case Decimal():
            return format(value, "f")
        case datetime() | date():
            return value.isoformat()
        case AbstractSet():
            return sorted(value)
        case PurePath():
            return str(value)
    raise TypeError(f"{type(value).__name__} cannot be written as JSON")


def to_json(value: Any) -> str:
    """Compact JSON in the value's own key order. Money becomes a string."""
    return json.dumps(value, default=_encode, separators=(",", ":"), allow_nan=False)


def canonical_json(value: Any) -> bytes:
    """Sorted keys, no spaces, UTF-8. What approvals are bound to and what then runs."""
    return json.dumps(
        value,
        default=_encode,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(value: Any) -> str:
    """SHA-256 of the canonical JSON of `value`."""
    return sha256(canonical_json(value))
