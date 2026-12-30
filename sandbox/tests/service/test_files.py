import hashlib
import io
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import requests
from conftest import URL, Job


def test_token_is_required() -> None:
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer"}):
        response = requests.get(f"{URL}/jobs/x/files", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"


def test_files_round_trip(job: Job) -> None:
    content = bytes(range(256)) * 5000
    stored = job.put("deep/er/data ü.bin", content)
    assert stored == {
        "path": "deep/er/data ü.bin",
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    assert job.get("deep/er/data ü.bin") == content
    assert job.files() == {"deep/er/data ü.bin": stored}
    assert job.session.delete(f"{job.url}/files/deep").status_code == 204
    assert job.files() == {}
    assert job.session.get(f"{job.url}/files/deep/er").status_code == 404


def test_paths_cannot_leave_the_workspace(job: Job) -> None:
    job.put("a.txt", "a")
    for path in ("..%2F..%2Fx", "a%2F..%2F..%2Fx", "%2Fetc%2Fpasswd", "a%00b"):
        for method in ("GET", "PUT", "DELETE"):
            response = job.session.request(method, f"{job.url}/files/{path}", data=b"x")
            assert response.status_code == 403, (method, path, response.text)
    assert job.session.get(f"{URL}/jobs/..%2F..%2Fetc/files").status_code in (404, 422)
    assert job.session.get(f"{URL}/jobs/.hidden/files").status_code == 422


def test_links_planted_by_a_program_are_not_followed(job: Job, other_job: Job) -> None:
    other_job.put("secret.txt", "secret")
    job.shell(
        f"ln -s /etc/passwd file; ln -s /run/dobby/token token; ln -s /etc folder;"
        f"ln -s ../../{other_job.id}/files other; mkfifo pipe; echo ok > real;"
        "python -c 'import socket; socket.socket(socket.AF_UNIX).bind(\"plug\")'"
    )
    for path in ("file", "token", "folder/passwd", "other/secret.txt"):
        assert job.session.get(f"{job.url}/files/{path}").status_code == 403, path
    for path in ("pipe", "plug"):
        assert job.session.get(f"{job.url}/files/{path}").status_code == 404, path
    assert job.session.put(f"{job.url}/files/other/new", data=b"x").status_code == 403
    assert list(job.files()) == ["real"]
    job.put("file", "replaces the link, not its target")
    assert job.get("file") == b"replaces the link, not its target"
    assert job.session.delete(f"{job.url}/files/other").status_code == 204
    assert list(other_job.files()) == ["secret.txt"]


def test_an_archive_becomes_a_folder(job: Job) -> None:
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w") as archive:
        archive.writestr("src/app.py", "print(1)")
    job.shell("mkdir -p work/B/gone; echo 1 > work/B/gone/x")
    url = f"{job.url}/archives/work/B"
    response = job.session.put(url, data=written.getvalue())
    assert response.json() == {"files": 1, "total_bytes": 8}
    assert list(job.files()) == ["work/B/src/app.py"]
    assert job.shell("cd work/B && echo 2 > src/new && python src/app.py")["stdout"] == "1\n"
    job.shell("chmod 000 work/B")
    response = job.session.put(url, data=written.getvalue())
    assert response.status_code == 403 and "chmod" in response.json()["error"]["message"]


def test_names_and_permissions_a_program_may_leave(job: Job) -> None:
    done = job.shell("echo 1 > $'caf\\xe9'; echo 1 > good; echo 1 > shut; chmod 000 shut; mkdir f")
    assert [file["path"] for file in done["changed_files"]] == ["caf\ufffd", "good", "shut"]
    listing = job.session.get(f"{job.url}/files").json()
    assert [file["path"] for file in listing["files"]] == ["good"] and listing["truncated"]
    response = job.session.get(f"{job.url}/files/shut")
    assert response.status_code == 403 and "chmod" in response.json()["error"]["message"]
    job.shell("touch f/x; chmod 000 f")
    for method in ("GET", "PUT", "DELETE"):
        assert job.session.request(method, f"{job.url}/files/f/x", data=b"").status_code == 403


def test_reading_a_file_that_is_growing(job: Job) -> None:
    job.shell("head -c 100000000 /dev/zero > log")
    with ThreadPoolExecutor() as pool:
        grow = "while true; do head -c 1000000 /dev/zero >> log; sleep 0.01; done"
        pool.submit(job.shell, grow, run_id="grow")
        time.sleep(0.5)
        assert len(job.get("log")) >= 100_000_000
        job.session.post(f"{job.url}/exec/grow/cancel")


def test_folders_closed_by_a_program_open_again(job: Job, other_job: Job) -> None:
    """Landlock does not cover chmod, and every program has the same user id."""
    other_job.put("mine", "1")
    job.shell("chmod 000 /workspaces/scratch /workspaces/incoming /workspaces/jobs /workspaces")
    assert other_job.get("mine") == b"1"
    assert other_job.shell("cat mine")["stdout"] == "1"
    job.shell("chmod 000 ../results ../../$(basename $(dirname $PWD))")
    assert job.put("a", "1")["size"] == 1


def test_deleting_a_job_removes_even_unreadable_folders(job: Job) -> None:
    job.shell("mkdir -p a/b && touch a/b/c && chmod 000 a/b && chmod 000 a ..")
    assert job.session.delete(job.url).status_code == 204
    assert job.session.get(f"{job.url}/files/a").status_code == 404
    assert job.files() == {}


def test_a_program_that_fails_because_it_filled_the_workspace_is_told_so(job: Job) -> None:
    done = job.shell("truncate -s 2G big; truncate -s 1M more; false")
    assert (done["exit_code"], done["disk_full"]) == (1, True), done


def test_a_full_workspace_can_be_cleared_by_a_program(job: Job) -> None:
    job.shell("truncate -s 2G big; truncate -s 1M more")
    assert job.session.put(f"{job.url}/files/new", data=b"x").status_code == 413
    done = job.shell("echo x > new")
    assert done["exit_code"] != 0 and done["disk_full"], done
    done = job.shell("rm big")
    assert (done["exit_code"], done["disk_full"]) == (0, False), done
    assert job.shell("echo x > new")["exit_code"] == 0
