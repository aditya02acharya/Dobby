"""Landlock: a process gives up access to files, TCP and other processes, for good.

Standard library only: this runs in the small launcher process before the untrusted program starts.
"""

import ctypes
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

# System call numbers are the same on x86-64 and arm64.
_CREATE_RULESET, _ADD_RULE, _RESTRICT_SELF = 444, 445, 446
_RULE_PATH = 1
_PR_SET_NO_NEW_PRIVS = 38

EXECUTE = 1 << 0
WRITE_FILE = 1 << 1
READ_FILE = 1 << 2
READ_DIR = 1 << 3
REMOVE_DIR = 1 << 4
REMOVE_FILE = 1 << 5
MAKE_CHAR = 1 << 6
MAKE_DIR = 1 << 7
MAKE_REG = 1 << 8
MAKE_SOCK = 1 << 9
MAKE_FIFO = 1 << 10
MAKE_BLOCK = 1 << 11
MAKE_SYM = 1 << 12
REFER = 1 << 13
TRUNCATE = 1 << 14

READ = EXECUTE | READ_FILE | READ_DIR
WRITE = READ | (TRUNCATE * 2 - 1) & ~MAKE_CHAR & ~MAKE_BLOCK
DEVICE = READ_FILE | WRITE_FILE
# Names in shared memory are random. Without READ_DIR one job cannot discover another job's.
UNLISTED = READ_FILE | WRITE_FILE | REMOVE_FILE | MAKE_REG | MAKE_SOCK | REFER | TRUNCATE
# LibreOffice insists on putting its sockets directly in /tmp.
SOCKETS = MAKE_SOCK | REMOVE_FILE
_FILE_ONLY = EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE

_TCP = 0b11  # bind and connect
_SCOPES = 0b11  # abstract Unix sockets and signals


@dataclass(frozen=True)
class Rules:
    """Paths a process may still use. Anything not named is refused; missing paths are skipped."""

    read: list[str] = field(default_factory=list)
    write: list[str] = field(default_factory=list)
    devices: list[str] = field(default_factory=list)
    unlisted: list[str] = field(default_factory=list)
    sockets: list[str] = field(default_factory=list)
    tcp: bool = False


_libc = ctypes.CDLL(None, use_errno=True)


def abi() -> int:
    """The kernel's Landlock version, or 0 when it is missing or disabled."""
    return max(0, _libc.syscall(_CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint(1)))


def restrict(rules: Rules) -> int:
    """Confine this process and everything it starts. Returns the version used, 0 for none."""
    version = abi()
    if version == 0:
        return 0
    handled = (1 << 13) - 1
    handled |= REFER if version >= 2 else 0
    handled |= TRUNCATE if version >= 3 else 0
    attributes = [handled]
    if version >= 4:
        attributes.append(0 if rules.tcp else _TCP)
    if version >= 6:
        attributes.append(_SCOPES)
    packed = struct.pack(f"={len(attributes)}Q", *attributes)
    ruleset = _check(_libc.syscall(_CREATE_RULESET, packed, ctypes.c_size_t(len(packed)), 0))
    try:
        for access, paths in (
            (READ, rules.read),
            (WRITE, rules.write),
            (DEVICE, rules.devices),
            (UNLISTED, rules.unlisted),
            (SOCKETS, rules.sockets),
        ):
            for path in paths:
                _allow(ruleset, path, access & handled)
        _check(_libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
        _check(_libc.syscall(_RESTRICT_SELF, ruleset, 0))
    finally:
        os.close(ruleset)
    return version


def _allow(ruleset: int, path: str, access: int) -> None:
    if not Path(path).exists():
        return
    if not Path(path).is_dir():
        access &= _FILE_ONLY
    parent = os.open(path, os.O_PATH | os.O_CLOEXEC)
    try:
        rule = struct.pack("=Qi", access, parent)
        _check(_libc.syscall(_ADD_RULE, ruleset, _RULE_PATH, rule, 0))
    finally:
        os.close(parent)


def _check(result: int) -> int:
    if result < 0:
        code = ctypes.get_errno()
        raise OSError(code, f"Landlock: {os.strerror(code)}")
    return result
