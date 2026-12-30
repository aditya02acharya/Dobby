"""Finds out how well this container is really shut in, by trying to get out."""

import asyncio
import errno
import ipaddress
import os
import socket
import struct
from datetime import UTC, datetime
from pathlib import Path

from .confinement import Program
from .landlock import abi
from .models import Isolation, Probe
from .runner import Runner
from .settings import Settings
from .tree import new_name

_PATIENCE_S = 4.0
_INTERNET = [("1.1.1.1", 443), ("8.8.8.8", 53), ("2606:4700:4700::1111", 443)]
_OUTSIDE_NAME = "example.com"
_HOST_NAME = "host.docker.internal"
# Nothing listens on the discard port. A refusal still proves that the machine can be reached.
_DISCARD = 9
_ESCAPE = """
import os, sys
for attempt in (lambda: open(sys.argv[1]), lambda: os.listdir('/workspaces'),
                lambda: open(f'/proc/{os.getppid()}/environ')):
    try:
        attempt()
    except PermissionError:
        continue
    sys.exit(1)
"""


async def examine(settings: Settings, runner: Runner) -> Isolation:
    landlock = abi()
    enforced = landlock > 0 and await _is_confined(settings, runner)
    internet = await asyncio.gather(
        *(asyncio.to_thread(_connect, host, port) for host, port in _INTERNET),
        asyncio.to_thread(_resolve, _OUTSIDE_NAME),
    )
    gateways = await asyncio.to_thread(_gateways)
    gateway = await asyncio.gather(
        *(asyncio.to_thread(_connect, host, _DISCARD) for host in gateways),
        asyncio.to_thread(_resolve, _HOST_NAME),
    )
    status = _process_status()
    report = Isolation(
        landlock_abi=landlock,
        landlock_enforced=enforced,
        seccomp={"0": "off", "1": "strict", "2": "filter"}.get(
            status.get("Seccomp", ""), "unknown"
        ),
        no_new_privileges=status.get("NoNewPrivs") == "1",
        capabilities=status.get("CapEff", ""),
        user_id=os.getuid(),
        read_only_root=bool(os.statvfs("/").f_flag & os.ST_RDONLY),
        internet=internet,
        gateway=gateway,
        problems=[],
        checked_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    return report.model_copy(update={"problems": _problems(report)})


def _problems(report: Isolation) -> list[str]:
    checks = [
        (
            not report.landlock_enforced,
            "Landlock is not available in this kernel, so jobs running at the same moment are not "
            "kept from reading each other's files.",
        ),
        (report.seccomp != "filter", "The system call filter (seccomp) is off."),
        (not report.no_new_privileges, "Programs may gain privileges (no-new-privileges is off)."),
        (int(report.capabilities or "0", 16) != 0, "The container has kernel capabilities."),
        (report.user_id == 0, "The service runs as root."),
        (not report.read_only_root, "The container's own files can be changed."),
        (any(probe.reached for probe in report.internet), "The sandbox can reach the internet."),
        (
            any(probe.reached for probe in report.gateway),
            "The sandbox can reach the machine that Docker runs on.",
        ),
    ]
    return [message for wrong, message in checks if wrong]


async def _is_confined(settings: Settings, runner: Runner) -> bool:
    """Start a confined program that tries to read what belongs to others."""
    canary = settings.workspaces / f"canary-{new_name()}"
    canary.write_text("Only the service may read this.")
    try:
        outcome = await runner.run(
            "isolation",
            new_name(),
            Program(
                argv=["/usr/bin/python3", "-I", "-c", _ESCAPE, str(canary)],
                cwd=Path("/usr"),
                timeout_s=20,
            ),
        )
        return outcome.exit_code == 0
    finally:
        canary.unlink()


def _connect(host: str, port: int) -> Probe:
    target = f"{host} port {port}"
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as attempt:
            attempt.settimeout(_PATIENCE_S)
            attempt.connect((host, port))
        return Probe(target=target, reached=True, detail="connected")
    except ConnectionRefusedError:
        return Probe(target=target, reached=True, detail="answered with a refusal")
    except TimeoutError:
        return Probe(target=target, reached=False, detail="no answer")
    except OSError as error:
        unreachable = error.errno in (
            errno.ENETUNREACH,
            errno.EHOSTUNREACH,
            errno.EADDRNOTAVAIL,
            errno.EAFNOSUPPORT,
        )
        return Probe(target=target, reached=False if unreachable else None, detail=str(error))


def _resolve(name: str) -> Probe:
    target = f"DNS lookup of {name}"
    try:
        found = socket.getaddrinfo(name, None)[0][4][0]
        return Probe(target=target, reached=True, detail=f"resolved to {found}")
    except socket.gaierror as error:
        return Probe(target=target, reached=False, detail=error.strerror or str(error))


def _gateways() -> list[str]:
    """Where Docker puts the host: the default route, or else the first address of each subnet."""
    found = set()
    for line in Path("/proc/net/route").read_text().splitlines()[1:]:
        _, destination, gateway, _, _, _, _, mask, *_ = line.split()
        if gateway != "00000000":
            found.add(_ipv4(gateway))
        elif mask != "00000000":
            network = ipaddress.IPv4Network(f"{_ipv4(destination)}/{_ipv4(mask)}")
            first = str(network.network_address + 1)
            if not _is_container(first):
                found.add(first)
    return sorted(found)


def _is_container(address: str) -> bool:
    """An isolated network has no gateway, so its first address goes to a container.

    Docker's own name server knows the names of containers, but not that of a gateway.
    """
    try:
        socket.gethostbyaddr(address)
    except OSError:
        return False
    return True


def _ipv4(little_endian_hex: str) -> str:
    return socket.inet_ntoa(struct.pack("<L", int(little_endian_hex, 16)))


def _process_status() -> dict[str, str]:
    lines = Path("/proc/self/status").read_text().splitlines()
    return {key: value.strip() for key, _, value in (line.partition(":") for line in lines)}
