"""What a hostile program tries. Needs a kernel with Landlock, like Docker Desktop 4.60+."""

import io
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import openpyxl
import pytest
import requests
from conftest import URL, Job


@pytest.fixture(scope="module")
def isolation() -> dict:
    for _ in range(60):
        if report := requests.get(f"{URL}/health").json()["isolation"]:
            return report
        time.sleep(0.5)
    pytest.fail("The isolation report never arrived")


def test_report_says_the_container_is_shut_in(isolation: dict) -> None:
    assert isolation["problems"] == []
    assert isolation["landlock_abi"] >= 1 and isolation["landlock_enforced"]
    assert isolation["seccomp"] == "filter" and isolation["read_only_root"]
    assert not any(probe["reached"] for probe in isolation["internet"] + isolation["gateway"])


@pytest.fixture
def neighbour(other_job: Job) -> Iterator[Job]:
    """A job with something to hide, busy at the same moment."""
    other_job.put("secret.txt", "secret")
    with ThreadPoolExecutor() as pool:
        script = "echo secret > /dev/shm/hidden; echo secret > $TMPDIR/x; sleep 987 # marker-9f"
        pool.submit(other_job.shell, script, run_id="busy")
        time.sleep(1)
        yield other_job
        still_running = other_job.session.post(f"{other_job.url}/exec/busy/cancel")
        assert still_running.status_code == 200


ATTEMPTS = {
    "its files": "cat /workspaces/jobs/{neighbour}/files/secret.txt",
    "job names": "ls /workspaces /workspaces/jobs",
    "check results": "ls /workspaces/jobs/{job}/results",
    "writing outside": "touch /workspaces/x /tmp/x /opt/x /dev/shm/../x",
    "temporary files": "ls /tmp || ls /workspaces/scratch",
    "shared memory": "ls /dev/shm",
    "the token": "cat /run/dobby/token",
    "environments": "cat /proc/1/environ /proc/$PPID/environ",
    "scripts": "cat /proc/[0-9]*/cmdline | tr '\\0' ' ' | grep 'marker-[9]f'",
}


@pytest.mark.parametrize("command", ATTEMPTS.values(), ids=ATTEMPTS)
def test_out_of_reach(job: Job, neighbour: Job, command: str) -> None:
    done = job.shell(command.format(job=job.id, neighbour=neighbour.id))
    assert done["exit_code"] != 0, done
    assert "secret\n" not in done["stdout"]


def test_cannot_signal_other_processes(job: Job, neighbour: Job) -> None:
    code = """
import os
for pid in range(1, 5000):
    try:
        if pid != os.getpid():
            os.kill(pid, 9)
            print('killed', pid)
    except (ProcessLookupError, PermissionError):
        pass
"""
    done = job.python(code)
    assert (done["exit_code"], done["stdout"]) == (0, "")


def test_multipath_tcp_is_no_way_around_the_loopback_rule(job: Job) -> None:
    code = (
        "import socket as s; s.socket(s.AF_INET, s.SOCK_STREAM, 262).connect(('127.0.0.1', 8070))"
    )
    done = job.python(code)
    assert done["exit_code"] == 1 and "Protocol not supported" in done["stderr"], done


@pytest.mark.parametrize("loopback", [False, True])
def test_udp_is_no_way_out(job: Job, loopback: bool) -> None:
    """Landlock has no rule for it, and a name server would carry a secret to the internet."""
    code = """
import socket as s
for family in (s.AF_INET, s.AF_INET6):
    for kind in (s.SOCK_DGRAM, s.SOCK_DGRAM | s.SOCK_CLOEXEC, s.SOCK_RAW, s.SOCK_SEQPACKET):
        try:
            s.socket(family, kind)
            print('opened', family, kind)
        except OSError:
            pass
s.socketpair()
s.socket(s.AF_INET, s.SOCK_STREAM | s.SOCK_NONBLOCK)
print('localhost', bool(s.getaddrinfo('localhost', 80)))
"""
    done = job.python(code, loopback=loopback)
    assert (done["exit_code"], done["stdout"]) == (0, "localhost True\n"), done


WATCH_OFFICE_SOCKETS = """
import os, re, socket, time
held, end = [], time.time() + 15
def connected(guest):
    guest.setblocking(False)
    try:
        return guest.recv(1) != b''
    except BlockingIOError:
        return True
while time.time() < end:
    for path in set(re.findall(r'/tmp/OSL_PIPE_\\d+_dobby\\S+', open('/proc/net/unix').read())):
        if not os.path.exists(path):
            inside = any(connected(guest) for guest in held[1::2])
            print('still in' if inside else 'listens, but cannot be reached')
            raise SystemExit
        if %s and path not in held:
            guest = socket.socket(socket.AF_UNIX)
            guest.connect(path)
            held += [path, guest]
    time.sleep(0.002)
"""


def test_nobody_else_commands_the_office_worker(job: Job, neighbour: Job) -> None:
    """The kernel's list of sockets shows one job where the LibreOffice of another listens.

    Its second socket, for a second start of the program, hangs up on everybody by itself.
    """
    book = openpyxl.Workbook()
    book.active.append([1, "=A1*2"])
    stream = io.BytesIO()
    book.save(stream)
    neighbour.put("m.xlsx", stream.getvalue())
    with ThreadPoolExecutor() as pool:
        watching = pool.submit(job.python, WATCH_OFFICE_SOCKETS % False)
        time.sleep(0.5)
        assert neighbour.post("recalculate", path="m.xlsx")["formula_count"] == 1
        assert watching.result()["stdout"] == "listens, but cannot be reached\n"
        for _ in range(8):  # on a busy machine the intruder may come too late
            watching = pool.submit(job.python, WATCH_OFFICE_SOCKETS % True)
            time.sleep(0.5)
            answer = neighbour.session.post(f"{neighbour.url}/recalculate", json={"path": "m.xlsx"})
            seen = watching.result()["stdout"]
            if answer.status_code == 422:
                break
            assert seen == "listens, but cannot be reached\n"
    assert answer.status_code == 422, answer.text
    assert "Another program connected" in answer.json()["error"]["message"]


def test_no_way_out_by_network(job: Job) -> None:
    code = """
import socket
for kind, address in ((1, ('1.1.1.1', 443)), (1, ('127.0.0.1', 8070)), (2, ('1.1.1.1', 53))):
    try:
        s = socket.socket(socket.AF_INET, kind); s.settimeout(3)
        s.connect(address); print('connected', kind, address)
    except OSError:
        pass
try:
    print(socket.gethostbyname('example.com'))
except OSError:
    pass
"""
    done = job.python(code)
    assert (done["exit_code"], done["stdout"]) == (0, ""), done
    assert "connected" not in job.python(code.replace(", 8070", ", 9"), loopback=True)["stdout"]
