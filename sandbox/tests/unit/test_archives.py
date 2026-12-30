import io
import os
import stat
import struct
import warnings
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dobby_sandbox import archives
from dobby_sandbox.app import create_app
from dobby_sandbox.archives import unpack
from dobby_sandbox.errors import CouldNotProcess, NotAllowed, SandboxError, TooLarge
from dobby_sandbox.settings import MB, Settings


def zipped(*entries: tuple[str | zipfile.ZipInfo, bytes]) -> bytes:
    written = io.BytesIO()
    with (
        warnings.catch_warnings(action="ignore"),  # two entries of one name
        zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED) as archive,
    ):
        for name, content in entries:
            archive.writestr(name, content)
    return written.getvalue()


def entry(name: str, mode: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3  # Unix
    info.external_attr = mode << 16
    return info


def opened(tmp_path: Path, data: bytes, largest_file: int = 256 * MB) -> Path:
    (tmp_path / "a.zip").write_bytes(data)
    folder = tmp_path / "folder"
    unpack(tmp_path / "a.zip", folder, largest_file=largest_file, check_room=lambda size: None)
    return folder


def test_the_files_come_out_as_they_went_in(tmp_path: Path) -> None:
    folder = opened(
        tmp_path,
        zipped(
            ("app/", b""),
            ("app/né w.py", b"x\r\ny"),
            ("empty/", b""),
            (entry("run.sh", stat.S_IFREG | 0o4777), b"echo"),
        ),
    )
    assert (folder / "app/né w.py").read_bytes() == b"x\r\ny"
    assert (folder / "empty").is_dir()
    assert stat.S_IMODE((folder / "run.sh").stat().st_mode) == 0o755
    assert not os.access(folder / "app/né w.py", os.X_OK) or os.getuid() == 0


@pytest.mark.parametrize(
    ("name", "mode", "error"),
    [
        ("/etc/passwd", 0, NotAllowed),
        ("a/../../b", 0, NotAllowed),
        ("link", stat.S_IFLNK | 0o777, NotAllowed),
        ("pipe", stat.S_IFIFO | 0o777, NotAllowed),
    ],
)
def test_what_leads_out_is_refused_before_anything_is_written(
    tmp_path: Path, name: str, mode: int, error: type[SandboxError]
) -> None:
    with pytest.raises(error):
        opened(tmp_path, zipped(("fine", b"x"), (entry(name, mode), b"/etc/passwd")))
    assert not (tmp_path / "folder").exists()


def test_too_many_entries(tmp_path: Path) -> None:
    with pytest.raises(TooLarge, match="5,000 entries"):
        opened(tmp_path, zipped(*((f"{number}", b"") for number in range(5001))))


def test_too_much_for_its_size(tmp_path: Path) -> None:
    with pytest.raises(TooLarge, match="100 times"):
        opened(tmp_path, zipped(("zeros", bytes(12 * MB))))
    (tmp_path / "small").mkdir()
    opened(tmp_path / "small", zipped(("zeros", bytes(5 * MB))))


def test_the_bytes_are_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archives, "_LARGEST", 3 * MB)
    with pytest.raises(TooLarge, match="more than 3 MB"):
        opened(tmp_path, zipped(("one", os.urandom(2 * MB)), ("two", os.urandom(2 * MB))))


def test_one_file_may_not_be_larger_than_an_upload(tmp_path: Path) -> None:
    with pytest.raises(TooLarge, match="at most 1 MB"):
        opened(tmp_path, zipped(("one", os.urandom(2 * MB))), largest_file=MB)


def test_a_declared_size_that_is_a_lie(tmp_path: Path) -> None:
    """Both places where a zip states it say ten bytes, and there are two megabytes."""
    data = zipped(("one", bytes(2 * MB)))
    lie = data.replace(struct.pack("<L", 2 * MB), struct.pack("<L", 10))
    assert lie != data
    with pytest.raises(CouldNotProcess):
        opened(tmp_path, lie)
    assert sum(file.stat().st_size for file in (tmp_path / "folder").rglob("*")) <= 10


@pytest.mark.parametrize(
    "data",
    [
        b"PK\x03\x04 no zip",
        zipped(("one", b"x"), ("one", b"y")),
        zipped(("one", b"x"), ("one/two", b"y")),
        zipped(("one", b"x" * 100)).replace(b"PK\x01\x02", b"PK\x01\x03"),
    ],
)
def test_a_damaged_archive(tmp_path: Path, data: bytes) -> None:
    with pytest.raises(CouldNotProcess):
        opened(tmp_path, data)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app(Settings(token="t", workspaces=tmp_path, min_free_bytes=0, min_free_files=0))
    app.state.service.workspaces.prepare()
    return TestClient(app, headers={"Authorization": "Bearer t"})


def paths(client: TestClient) -> list[str]:
    return [file["path"] for file in client.get("/jobs/a/files").json()["files"]]


def test_an_archive_takes_the_place_of_a_folder(client: TestClient, tmp_path: Path) -> None:
    client.put("/jobs/a/files/work/B/old.py", content=b"old")
    response = client.put(
        "/jobs/a/archives/work/B", content=zipped(("app/new.py", b"new"), ("read me", b"x"))
    )
    assert response.json() == {"files": 2, "total_bytes": 4}
    assert paths(client) == ["work/B/read me", "work/B/app/new.py"]
    assert list((tmp_path / "incoming").iterdir()) == []


def test_a_refused_archive_leaves_the_folder_as_it_was(client: TestClient, tmp_path: Path) -> None:
    client.put("/jobs/a/files/work/B/old.py", content=b"old")
    response = client.put("/jobs/a/archives/work/B", content=zipped(("../x", b"new")))
    assert response.status_code == 403
    assert paths(client) == ["work/B/old.py"]
    assert list((tmp_path / "incoming").iterdir()) == []
    assert client.put("/jobs/a/archives/%2E%2E/b", content=zipped()).status_code in (403, 404)


def test_a_planted_link_is_not_followed(client: TestClient, tmp_path: Path) -> None:
    client.put("/jobs/a/files/x", content=b"")
    outside = tmp_path / "outside"
    outside.mkdir()
    files = tmp_path / "jobs/a/files"
    (files / "link").symlink_to(outside)
    assert client.put("/jobs/a/archives/link/B", content=zipped(("f", b""))).status_code == 403
    assert client.put("/jobs/a/archives/link", content=zipped(("f", b""))).status_code == 200
    assert list(outside.iterdir()) == []
    assert (files / "link").is_dir() and not (files / "link").is_symlink()


def test_what_was_no_folder_before_leaves_nothing_behind(
    client: TestClient, tmp_path: Path
) -> None:
    client.put("/jobs/a/files/shop", content=b"a file")
    assert client.put("/jobs/a/archives/shop", content=zipped(("f", b""))).status_code == 200
    (tmp_path / "jobs/a/files/link").symlink_to(tmp_path)
    assert client.put("/jobs/a/archives/link", content=zipped(("f", b""))).status_code == 200
    assert list((tmp_path / "incoming").iterdir()) == []


def test_health_says_how_large_a_file_may_be(tmp_path: Path) -> None:
    app = create_app(Settings(token="t", workspaces=tmp_path, max_file_bytes=5))
    app.state.service.workspaces.prepare()
    client = TestClient(app, headers={"Authorization": "Bearer t"})
    assert client.get("/health").json()["max_file_bytes"] == 5
    assert client.put("/jobs/a/files/x", content=b"123456").status_code == 413
    assert client.put("/jobs/a/archives/x", content=zipped()).status_code == 413
