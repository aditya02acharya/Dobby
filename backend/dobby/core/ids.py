"""Identifiers that sort by creation time and say what they name, such as `job_06a1…`."""

from uuid import uuid7

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"  # Crockford base 32: keeps byte order, no i l o u
_LENGTH = 26  # 128 bits at 5 bits a character


def new_id(prefix: str) -> str:
    number = uuid7().int
    characters = [_ALPHABET[(number >> (5 * place)) & 31] for place in reversed(range(_LENGTH))]
    return f"{prefix}_{''.join(characters)}"
