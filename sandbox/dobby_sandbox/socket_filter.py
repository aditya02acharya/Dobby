"""Refuses Multipath TCP, which Landlock lets past its rules for TCP.

An MPTCP socket can talk to an ordinary TCP server, so without this a program that was not given
`loopback` could still reach another job's local server. Standard library only, for the launcher.
"""

import ctypes
import errno
import os
import struct

_PR_SET_NO_NEW_PRIVS, _PR_SET_SECCOMP, _MODE_FILTER = 38, 22, 2
_IPPROTO_MPTCP = 262
_ALLOW, _REFUSE = 0x7FFF0000, 0x00050000  # SECCOMP_RET_ALLOW, SECCOMP_RET_ERRNO

# Classic BPF: load a word of `struct seccomp_data`, compare it, return a verdict.
_LOAD, _EQUAL, _AT_LEAST, _RETURN = 0x20, 0x15, 0x35, 0x06
_NUMBER, _ARCHITECTURE, _THIRD_ARGUMENT = 0, 4, 32
_X32 = 0x40000000  # first number of a second x86 system call table

# machine -> its audit architecture, that of its 32-bit mode, the number of socket()
_MACHINES = {
    "x86_64": (0xC000003E, 0x40000003, 41),
    "aarch64": (0xC00000B7, 0x40000028, 198),
}


class _Program(ctypes.Structure):
    _fields_ = (("length", ctypes.c_ushort), ("instructions", ctypes.c_char_p))


def refuse_multipath_tcp() -> None:
    """Apply to this process and everything it starts. Does nothing on other machines."""
    if (machine := os.uname().machine) not in _MACHINES:
        return
    native, compat, socket_call = _MACHINES[machine]
    # (code, steps to skip when true, steps to skip when false, operand)
    steps = [
        (_LOAD, 0, 0, _ARCHITECTURE),
        (_EQUAL, 6, 0, compat),  # its numbers differ, and nothing in the image needs it
        (_EQUAL, 0, 6, native),
        (_LOAD, 0, 0, _NUMBER),
        (_AT_LEAST, 3, 0, _X32),
        (_EQUAL, 0, 3, socket_call),
        (_LOAD, 0, 0, _THIRD_ARGUMENT),
        (_EQUAL, 2, 1, _IPPROTO_MPTCP),
        (_RETURN, 0, 0, _REFUSE | errno.ENOSYS),
        (_RETURN, 0, 0, _ALLOW),
        (_RETURN, 0, 0, _REFUSE | errno.EPROTONOSUPPORT),
    ]
    program = _Program(len(steps), b"".join(struct.pack("=HBBI", *step) for step in steps))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    if libc.prctl(_PR_SET_SECCOMP, _MODE_FILTER, ctypes.byref(program), 0, 0) != 0:
        code = ctypes.get_errno()
        raise OSError(code, f"System call filter: {os.strerror(code)}")
