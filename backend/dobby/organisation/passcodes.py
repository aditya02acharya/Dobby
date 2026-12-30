"""Storing passcodes so that a copy of the database does not reveal them."""

import asyncio
import base64
import hashlib
import hmac
import os

_COST, _BLOCK, _PARALLEL = 2**15, 8, 1  # about 32 MB and 60 ms for each guess
_MAX_MEMORY = 64 * 1024 * 1024


async def hash_passcode(passcode: str) -> str:
    salt = os.urandom(16)
    digest = await asyncio.to_thread(_derive, passcode, salt)
    return f"scrypt.{base64.b64encode(salt).decode()}.{base64.b64encode(digest).decode()}"


async def passcode_matches(passcode: str, stored: str | None) -> bool:
    """Takes as long when there is nothing to compare with, so timing does not reveal who exists."""
    if stored is None:
        await asyncio.to_thread(_derive, passcode, b"nobody has this name")
        return False
    _, salt, expected = stored.split(".")
    digest = await asyncio.to_thread(_derive, passcode, base64.b64decode(salt))
    return hmac.compare_digest(digest, base64.b64decode(expected))


def _derive(passcode: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        passcode.encode(), salt=salt, n=_COST, r=_BLOCK, p=_PARALLEL, maxmem=_MAX_MEMORY
    )
