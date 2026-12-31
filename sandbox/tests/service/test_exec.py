import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
from conftest import URL, Job


def test_result_of_a_program(job: Job) -> None:
    job.put("old.txt", "1")
    job.put("gone.txt", "1")
    done = job.shell(
        "cat; echo problem >&2; echo $GREETING; echo 22 > old.txt; rm gone.txt; "
        "echo n > new; exit 3",
        stdin="typed\n",
        env={"GREETING": "hello"},
    )
    assert (done["exit_code"], done["stdout"], done["stderr"]) == (3, "typed\nhello\n", "problem\n")
    changes = {file["path"]: file["change"] for file in done["changed_files"]}
    assert changes == {"gone.txt": "deleted", "new": "created", "old.txt": "modified"}
    assert not done["timed_out"] and not done["truncated"] and done["processes_left"] == 0


def test_environment_is_clean_and_private(job: Job) -> None:
    done = job.shell("env; echo $HOME; ls -A $TMPDIR; touch $TMPDIR/x; pwd")
    assert "TOKEN" not in done["stdout"]
    assert done["exit_code"] == 0
    assert job.shell("ls -A $TMPDIR")["stdout"] == "home\nscript\n"


def test_common_libraries_and_node(job: Job) -> None:
    names = (
        "pandas numpy scipy matplotlib sklearn openpyxl docx pptx pypdf pdfplumber PIL lxml bs4 "
        "duckdb sympy statsmodels.api networkx jinja2 pytest playwright fastapi requests yaml"
    )
    done = job.python("\n".join(f"import {name}" for name in names.split()), timeout_s=120)
    assert (done["exit_code"], done["stderr"]) == (0, "")
    assert job.shell("node -e 'console.log(1+1)'; ruff --version")["stdout"].startswith("2\nruff")
    plot = "import matplotlib.pyplot as p; p.plot([1,2]); p.title('日本'); p.savefig('a.png')"
    done = job.python(plot)
    assert done["exit_code"] == 0 and done["changed_files"][0]["path"] == "a.png", done


def test_multiprocessing_works(job: Job) -> None:
    job.put(
        "m.py",
        "from concurrent.futures import ProcessPoolExecutor as P\n"
        "if __name__ == '__main__':\n"
        "    with P(3) as p: print(sum(p.map(abs, range(-100, 0))))\n",
    )
    done = job.post("exec", argv=["python", "m.py"])
    assert done["stdout"] == "5050\n", done["stderr"]


def test_output_keeps_both_ends(job: Job) -> None:
    done = job.python("print('start'); print('x' * 5_000_000); print('end')")
    assert done["truncated"]
    assert done["stdout"].startswith("start\n") and done["stdout"].endswith("end\n")
    assert "bytes left out" in done["stdout"] and len(done["stdout"]) < 250_000


def test_missing_program_is_explained(job: Job) -> None:
    status, message = job.refusal("exec", argv=["no-such-program"])
    assert status == 422 and "no-such-program" in message
    status, message = job.refusal("exec", argv=["x" * 200_000])
    assert status == 422 and "Could not start" in message
    status, message = job.refusal("exec")
    assert status == 400


ESCAPES = """
setsid sleep 987 & nohup sleep 987 >/dev/null 2>&1 &
python -c '
import os, time
if os.fork() == 0:
    os.setsid()
    if os.fork() == 0:
        time.sleep(987)
' &
"""


def _running(job: Job) -> int:
    return job.session.get(f"{URL}/health").json()["running"]


def test_timeout_ends_every_descendant(job: Job) -> None:
    started = time.monotonic()
    done = job.shell(ESCAPES + "sleep 987", timeout_s=1.5)
    assert done["timed_out"] and done["processes_left"] == 0
    assert time.monotonic() - started < 5
    assert _running(job) == 0


def test_background_processes_end_with_the_program(job: Job) -> None:
    started = time.monotonic()
    done = job.shell(ESCAPES + "echo main done")
    assert (done["exit_code"], done["stdout"], done["processes_left"]) == (0, "main done\n", 0)
    assert time.monotonic() - started < 5


def test_cancel_returns_when_everything_is_gone(job: Job) -> None:
    with ThreadPoolExecutor() as pool:
        running = pool.submit(job.shell, ESCAPES + "echo up; sleep 987", run_id="mine")
        time.sleep(1)
        started = time.monotonic()
        cancelled = job.session.post(f"{job.url}/exec/mine/cancel").json()
        assert cancelled == {"run_id": "mine", "processes_left": 0}
        assert time.monotonic() - started < 3
        done = running.result(timeout=5)
    assert done["cancelled"] and done["stdout"] == "up\n"
    assert job.session.post(f"{job.url}/exec/mine/cancel").status_code == 404


def test_hanging_up_ends_the_run(job: Job) -> None:
    with pytest.raises(requests.exceptions.ReadTimeout):
        job.session.post(f"{job.url}/exec", json={"shell": "sleep 987"}, timeout=1)
    time.sleep(2)
    assert _running(job) == 0


def test_deleting_a_job_ends_its_runs(job: Job) -> None:
    with ThreadPoolExecutor() as pool:
        body = {"shell": "sleep 987"}
        running = pool.submit(job.session.post, f"{job.url}/exec", json=body, timeout=300)
        time.sleep(1)
        assert job.session.delete(job.url).status_code == 204
        ended = running.result(timeout=5)
    # Which of the two is quicker to look at the folder is chance.
    assert ended.status_code == 404 or ended.json()["cancelled"], ended.text
    assert (
        job.session.get(f"{job.url}/files/x").json()["error"]["message"].startswith("There is no")
    )


def test_same_run_id_twice_is_refused(job: Job) -> None:
    with ThreadPoolExecutor() as pool:
        pool.submit(job.shell, "sleep 3", run_id="same")
        time.sleep(0.7)
        status, _ = job.refusal("exec", shell="true", run_id="same")
        job.session.post(f"{job.url}/exec/same/cancel")
    assert status == 409


def test_waiting_run_can_be_cancelled(job: Job, other_job: Job) -> None:
    with ThreadPoolExecutor() as pool:
        for number in range(3):
            pool.submit(other_job.shell, "sleep 987", run_id=f"r{number}")
        time.sleep(1)
        waiting = pool.submit(job.shell, "echo never", run_id="late")
        time.sleep(0.5)
        assert job.session.get(f"{URL}/health").json()["waiting"] == 1
        job.session.post(f"{job.url}/exec/late/cancel")
        done = waiting.result(timeout=5)
        assert done["cancelled"] and done["exit_code"] is None and done["stdout"] == ""
        other_job.session.delete(other_job.url)


def test_fork_bomb_is_contained(job: Job) -> None:
    for _ in range(3):  # what one bomb leaves behind would starve the next
        done = job.shell("bomb() { bomb | bomb & }; bomb; sleep 987", timeout_s=60)
        assert done["too_many_processes"] and done["processes_left"] == 0, done
    assert job.shell(MANY)["stdout"] == "fine\n"


MANY = "for n in $(seq 380); do sleep 3 & done; wait && echo fine"


def test_every_run_may_have_as_many_processes_as_its_neighbours(job: Job, other_job: Job) -> None:
    with ThreadPoolExecutor() as pool:
        runs = [pool.submit(each.shell, MANY) for each in (job, other_job, other_job)]
        assert [run.result()["stdout"] for run in runs] == ["fine\n"] * 3


@pytest.mark.parametrize(
    "script",
    [
        "for n in $(seq 1000); do sleep 60 & done; wait",
        """python -c '
import threading, time
for _ in range(450): threading.Thread(target=time.sleep, args=(60,)).start()'""",
    ],
)
def test_who_takes_too_many_is_ended_and_the_others_go_on(
    job: Job, other_job: Job, script: str
) -> None:
    with ThreadPoolExecutor() as pool:
        steady = pool.submit(other_job.shell, "for n in $(seq 40); do sleep 0.1; done; echo fine")
        time.sleep(0.5)
        started = time.monotonic()
        done = job.shell(script)
        assert done["too_many_processes"] and done["processes_left"] == 0, done
        assert time.monotonic() - started < 20
        assert steady.result()["stdout"] == "fine\n"


def test_running_out_of_memory_is_reported(job: Job) -> None:
    done = job.python("x = []\nwhile True: x.append(bytearray(50_000_000))", timeout_s=60)
    assert done["out_of_memory"] and done["exit_code"] != 0
    assert job.shell("echo fine")["stdout"] == "fine\n"


def test_loopback_only_when_asked_and_never_at_the_same_time(job: Job, other_job: Job) -> None:
    serve = (
        "import socket, time\n"
        "s = socket.socket(); s.setsockopt(1, 2, 1); s.bind(('127.0.0.1', 8001)); s.listen()\n"
        "c = socket.create_connection(('127.0.0.1', 8001)); a, _ = s.accept()\n"
        "c.sendall(b'hi'); print(a.recv(2)); time.sleep(1)"
    )
    refused = job.python(serve)
    assert refused["exit_code"] == 1 and "PermissionError" in refused["stderr"]
    with ThreadPoolExecutor() as pool:
        runs = [pool.submit(each.python, serve, loopback=True) for each in (job, other_job)]
        for run in runs:
            assert run.result()["stdout"] == "b'hi'\n", run.result()


def test_parallel_jobs(job: Job, other_job: Job) -> None:
    barrier = threading.Barrier(2)

    def work(each: Job) -> str:
        barrier.wait()
        return each.shell("sleep 4; echo $PWD > where; cat where")["stdout"]

    started = time.monotonic()
    with ThreadPoolExecutor() as pool:
        places = list(pool.map(work, (job, other_job)))
    assert len(set(places)) == 2 and time.monotonic() - started < 7
