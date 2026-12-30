"""Leaves a program ordinary TCP as its only way to talk over a network.

Landlock has rules for TCP and for nothing else. UDP would go past them, to other containers or to
Docker's name server, and so would Multipath TCP, whose sockets can talk to an ordinary TCP server.
Standard library only, for the launcher.
"""

import ctypes
import errno
import os
import socket
import struct

_PR_SET_NO_NEW_PRIVS, _PR_SET_SECCOMP, _MODE_FILTER = 38, 22, 2
_IPPROTO_MPTCP = 262
_IO_URING_SETUP = 425  # it opens sockets without calling socket()
_ALLOW, _REFUSE = 0x7FFF0000, 0x00050000  # SECCOMP_RET_ALLOW, SECCOMP_RET_ERRNO

# Classic BPF: load a word of `struct seccomp_data`, compare it, return a verdict.
_LOAD, _AND, _EQUAL, _AT_LEAST, _RETURN = 0x20, 0x54, 0x15, 0x35, 0x06
_NUMBER, _ARCHITECTURE, _FAMILY, _TYPE, _PROTOCOL = 0, 4, 16, 24, 32
_TYPE_BITS = 0xF  # the rest are flags such as SOCK_CLOEXEC
_X32 = 0x40000000  # first number of a second x86 system call table

# machine -> its audit architecture, that of its 32-bit mode, the number of socket()
_MACHINES = {
    "x86_64": (0xC000003E, 0x40000003, 41),
    "aarch64": (0xC00000B7, 0x40000028, 198),
}


class _Program(ctypes.Structure):
    _fields_ = (("length", ctypes.c_ushort), ("instructions", ctypes.c_char_p))


def allow_only_tcp() -> None:
    """Apply to this process and everything it starts. Does nothing on other machines.

    Unix sockets are not affected.
    """
    if (machine := os.uname().machine) not in _MACHINES:
        return
    native, compat, socket_call = _MACHINES[machine]
    no_such_call = (_RETURN, 0, 0, _REFUSE | errno.ENOSYS)
    no_such_protocol = (_RETURN, 0, 0, _REFUSE | errno.EPROTONOSUPPORT)
    allow = (_RETURN, 0, 0, _ALLOW)
    # (code, steps to skip when true, steps to skip when false, operand)
    steps = [
        (_LOAD, 0, 0, _ARCHITECTURE),
        (_EQUAL, 0, 1, compat),  # its numbers differ, and nothing in the image needs it
        no_such_call,
        (_EQUAL, 1, 0, native),
        allow,
        (_LOAD, 0, 0, _NUMBER),
        (_AT_LEAST, 1, 0, _X32),
        (_EQUAL, 0, 1, _IO_URING_SETUP),
        no_such_call,
        (_EQUAL, 1, 0, socket_call),
        allow,
        (_LOAD, 0, 0, _FAMILY),
        (_EQUAL, 2, 0, socket.AF_INET),
        (_EQUAL, 1, 0, socket.AF_INET6),
        allow,
        (_LOAD, 0, 0, _TYPE),
        (_AND, 0, 0, _TYPE_BITS),
        (_EQUAL, 1, 0, socket.SOCK_STREAM),
        no_such_protocol,
        (_LOAD, 0, 0, _PROTOCOL),
        (_EQUAL, 0, 1, _IPPROTO_MPTCP),
        no_such_protocol,
        allow,
    ]
    program = _Program(len(steps), b"".join(struct.pack("=HBBI", *step) for step in steps))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    if libc.prctl(_PR_SET_SECCOMP, _MODE_FILTER, ctypes.byref(program), 0, 0) != 0:
        code = ctypes.get_errno()
        raise OSError(code, f"System call filter: {os.strerror(code)}")
