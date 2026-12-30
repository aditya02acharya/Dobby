"""Encryption of stored credentials with AES-256-GCM.

This protects a copy of the database. It does not protect a machine whose `keys` volume is also
readable by the attacker.
"""

import base64
import json
import os
import secrets
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import DobbyError

_NONCE_BYTES = 12
_TAG_BYTES = 16


class SecretUnreadable(DobbyError):
    code = "secret_unreadable"


class KeyRing:
    """Versioned master keys in one file: `{"current": 1, "keys": {"1": "<base64>"}}`.

    To rotate, add a new version to the file and make it current. Old versions must stay for as
    long as anything sealed with them exists.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._current = 0
        self._keys: dict[int, bytes] = {}

    def current(self) -> tuple[int, bytes]:
        if not self._keys:
            self._load()
        return self._current, self._keys[self._current]

    def get(self, version: int) -> bytes:
        if version not in self._keys:
            self._load()  # another process may have rotated the key since we read the file
        if version not in self._keys:
            raise SecretUnreadable(
                f"A stored credential needs master key {version}, which is not in {self._path}. "
                "Restore that file from a backup, or enter the credential again."
            )
        return self._keys[version]

    def _load(self) -> None:
        if not self._path.exists():
            self._create()
        try:
            content = json.loads(self._path.read_bytes())
            keys = {int(v): base64.b64decode(k) for v, k in content["keys"].items()}
            current = int(content["current"])
            if current not in keys or any(len(key) != 32 for key in keys.values()):
                raise ValueError("a key is missing or has the wrong length")  # noqa: TRY301
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise SecretUnreadable(
                f"The master key file {self._path} is damaged: {error}. Restore it from a backup."
            ) from error
        self._current, self._keys = current, keys

    def _create(self) -> None:
        """Create the file whole or not at all, even when two processes start together."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        key = base64.b64encode(AESGCM.generate_key(bit_length=256)).decode()
        content = json.dumps({"current": 1, "keys": {"1": key}}).encode()
        draft = self._path.with_name(f".{self._path.name}.{secrets.token_hex(8)}")
        descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            # A link fails when the name is taken, where a rename would replace the other's key.
            with suppress(FileExistsError):
                self._path.hardlink_to(draft)
        finally:
            draft.unlink()


class SecretBox:
    """Seals text so that it opens only in the place it was sealed for.

    `context` names that place, for example `"gateway:gw_…:openrouter.ai"`. A sealed value that is
    copied to another row, or used for another host, does not open.
    """

    def __init__(self, keys: KeyRing, on_open: Callable[[str], None] | None = None) -> None:
        self._keys = keys
        self._on_open = on_open  # lets the log filter learn each credential before it is used

    def prepare(self) -> None:
        """Create the master key if there is none, so that a wrong path shows up at the start."""
        self._keys.current()

    def seal(self, plaintext: str, *, context: str) -> str:
        version, key = self._keys.current()
        nonce = os.urandom(_NONCE_BYTES)
        sealed = AESGCM(key).encrypt(nonce, plaintext.encode(), _associated(version, context))
        return f"v{version}.{base64.urlsafe_b64encode(nonce + sealed).decode()}"

    def open(self, token: str, *, context: str) -> str:
        version, nonce, sealed = _parse(token)
        key = self._keys.get(version)
        try:
            plaintext = AESGCM(key).decrypt(nonce, sealed, _associated(version, context)).decode()
        except InvalidTag as error:
            raise SecretUnreadable(
                "A stored credential does not open with the current master key or belongs to a "
                "different address. Enter it again."
            ) from error
        if self._on_open:
            self._on_open(plaintext)
        return plaintext


def _associated(version: int, context: str) -> bytes:
    return f"v{version}:{context}".encode()


def _parse(token: str) -> tuple[int, bytes, bytes]:
    """The key version, the nonce and the encrypted text."""
    name, _, body = token.partition(".")
    try:
        version, data = int(name.removeprefix("v")), base64.urlsafe_b64decode(body)
    except ValueError as error:
        raise SecretUnreadable("A stored credential is damaged. Enter it again.") from error
    if len(data) < _NONCE_BYTES + _TAG_BYTES:
        raise SecretUnreadable("A stored credential is damaged. Enter it again.")
    return version, data[:_NONCE_BYTES], data[_NONCE_BYTES:]
