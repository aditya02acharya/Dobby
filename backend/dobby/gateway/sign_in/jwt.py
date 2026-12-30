"""Signing the short statements with which a program proves who it is to a token server."""

import base64
import json
from collections.abc import Mapping
from typing import Any

from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import load_pem_private_key

_PSS = padding.PSS(mgf=padding.MGF1(SHA256()), salt_length=padding.PSS.DIGEST_LENGTH)


def read_private_key(pem: str) -> RSAPrivateKey:
    """Raises ValueError with what is wrong, in words that hold nothing of the key."""
    try:
        key = load_pem_private_key(pem.encode(), password=None)
    except TypeError as error:
        raise ValueError("The private key is protected by a password. Remove it first.") from error
    except ValueError as error:
        raise ValueError("The private key cannot be read. Paste all of it.") from error
    if not isinstance(key, RSAPrivateKey):
        raise ValueError("The private key is not an RSA key.")  # noqa: TRY004 - a wrong value
    return key


def signed(key_pem: str, header: Mapping[str, str], claims: Mapping[str, Any]) -> str:
    """A JSON web token, with the algorithm its header names: RS256 or PS256."""
    content = f"{_part(header)}.{_part(claims)}"
    how = _PSS if header["alg"] == "PS256" else padding.PKCS1v15()
    signature = read_private_key(key_pem).sign(content.encode(), how, SHA256())
    return f"{content}.{encoded(signature)}"


def encoded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _part(value: Mapping[str, Any]) -> str:
    return encoded(json.dumps(value, separators=(",", ":")).encode())
