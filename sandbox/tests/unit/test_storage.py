import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

from dobby_sandbox.errors import Conflict, NotAllowed, NotFound, TooLarge
from dobby_sandbox.settings import Settings, load_settings
from dobby_sandbox.tree import Stamp, Tree, split
from dobby_sandbox.workspace import Workspaces


@pytest.fixture
def spaces(tmp_path: Path) -> Workspaces:
    settings = Settings(token="t", workspaces=tmp_path, min_free_bytes=0, max_job_bytes=100)
    spaces = Workspaces(settings)
    spaces.prepare()
    return spaces


@pytest.mark.parametrize("path", ["", "/", "/etc", "..", "a/../b", "a\0b", ".", "x" * 300])
def test_paths_that_are_refused(path: str) -> None:
    with pytest.raises(NotAllowed):
        split(path)


def test_a_folder_swapped_for_a_link_is_not_followed(tmp_path: Path) -> None:
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret").write_text("secret")
    (root / "folder").symlink_to(outside)
    tree = Tree(root)
    for act in (tree.open, tree.delete, lambda path: tree.move_in(outside / "secret", path)):
        with pytest.raises(NotAllowed):
            act("folder/secret")
    assert list(tree.entries()) == []


def test_a_folder_cannot_be_replaced_by_a_file(tmp_path: Path) -> None:
    (tmp_path / "root" / "folder").mkdir(parents=True)
    upload = tmp_path / "upload"
    upload.write_text("x")
    with pytest.raises(Conflict):
        Tree(tmp_path / "root").move_in(upload, "folder")


def test_changes_are_noticed_even_when_time_and_size_are_restored(spaces: Workspaces) -> None:
    workspace = spaces.open("job")
    file = workspace.files.root / "a"
    file.write_text("one")
    before, info = workspace.snapshot(), file.stat()
    time.sleep(0.01)
    file.write_text("two")
    os.utime(file, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert [change.change for change in workspace.changes_since(before)[0]] == ["modified"]


def test_a_file_is_read_again_only_when_it_changed(
    spaces: Workspaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dobby_sandbox.workspace._SETTLED_NS", 0)
    read: list[str] = []
    original = Tree.stamped_sha256

    def counting(tree: Tree, path: str) -> tuple[Stamp, str]:
        read.append(path)
        return original(tree, path)

    monkeypatch.setattr(Tree, "stamped_sha256", counting)
    root = spaces.open("job").files.root
    (root / "a").write_text("one")
    (root / "b").write_text("two")
    time.sleep(0.01)
    first = spaces.open("job").listing()
    assert spaces.open("job").listing() == first
    assert read == ["a", "b"]
    info = (root / "a").stat()
    (root / "a").write_text("six")
    os.utime(root / "a", ns=(info.st_atime_ns, info.st_mtime_ns))
    time.sleep(0.01)
    assert spaces.open("job").listing() != first
    assert read == ["a", "b", "a"]


def test_a_file_that_was_just_written_is_not_remembered(spaces: Workspaces) -> None:
    """It may change once more before the clock of the file system goes on."""
    workspace = spaces.open("job")
    (workspace.files.root / "a").write_text("one")
    workspace.listing()
    assert workspace._hashes == {}


def test_a_job_has_a_size_limit(spaces: Workspaces) -> None:
    workspace = spaces.open("job")
    spaces.check_space(workspace, adding=100)
    with pytest.raises(TooLarge):
        spaces.check_space(workspace, adding=101)


def test_reaper_removes_only_what_is_old_and_idle(tmp_path: Path, spaces: Workspaces) -> None:
    long_ago = time.time() - 100 * 3600
    for job in ("old", "busy", "fresh"):
        workspace = spaces.open(job)
        result = workspace.results.root / workspace.new_result()
        os.utime(result, (long_ago, long_ago))
        if job != "fresh":
            os.utime(workspace.root, (long_ago, long_ago))
    assert spaces.reap(busy={"busy"}) == ["old"]
    assert list(spaces.existing("fresh").results.root.iterdir()) == []
    assert len(list((tmp_path / "jobs/busy/results").iterdir())) == 1
    with pytest.raises(NotFound):
        spaces.existing("old")


def test_a_workspace_removed_while_it_is_looked_up_does_not_come_back(
    tmp_path: Path, spaces: Workspaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    spaces.open("job")
    look = os.utime

    def removed_meanwhile(path: Path) -> None:
        look(path)
        assert spaces.remove("job")

    monkeypatch.setattr("dobby_sandbox.workspace.os.utime", removed_meanwhile)
    with pytest.raises(NotFound):
        spaces.existing("job").snapshot()
    assert not (tmp_path / "jobs" / "job").exists()


def test_of_a_flood_of_changes_the_deepest_are_left_out(
    spaces: Workspaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dobby_sandbox.workspace._MAX_CHANGES", 2)
    workspace = spaces.open("job")
    before = workspace.snapshot()
    (workspace.files.root / "a" / "b").mkdir(parents=True)
    for path in ("a/b/1", "a/b/2", "a/result.csv", "z.txt"):
        (workspace.files.root / path).touch()
    changed, left_out = workspace.changes_since(before)
    assert ([file.path for file in changed], left_out) == (["a/result.csv", "z.txt"], 2)


def test_starts_again_after_a_program_locked_its_folders(tmp_path: Path) -> None:
    spaces = Workspaces(Settings(token="t", workspaces=tmp_path, min_free_bytes=0))
    spaces.prepare()
    locked = tmp_path / "scratch" / "run-1" / "locked"
    locked.mkdir(parents=True)
    (locked / "file").touch()
    results = spaces.open("job").results.root
    for folder in (locked, results, tmp_path / "scratch", tmp_path / "jobs", tmp_path):
        folder.chmod(0)
    spaces.prepare()
    assert list((tmp_path / "scratch").iterdir()) == []
    results.chmod(0)
    assert spaces.reap(busy=set()) == []
    assert spaces.remove("job")


def test_token_comes_from_the_environment_or_a_file(tmp_path: Path) -> None:
    file = tmp_path / "token"
    assert load_settings({"DOBBY_SANDBOX_TOKEN": "abc"}).token == "abc"
    created = load_settings({"DOBBY_SANDBOX_TOKEN_FILE": str(file)}).token
    assert len(created) > 30 and file.read_text() == created
    assert load_settings({"DOBBY_SANDBOX_TOKEN_FILE": str(file)}).token == created
    with pytest.raises(ValueError, match="DOBBY_SANDBOX_TOKEN"):
        load_settings({})
    changed = load_settings({"DOBBY_SANDBOX_TOKEN": "t", "DOBBY_SANDBOX_MAX_JOB_MB": "10"})
    assert changed == replace(changed, max_job_bytes=10 * 2**20)
    changed = load_settings({"DOBBY_SANDBOX_TOKEN": "t", "DOBBY_SANDBOX_MAX_FILE_MB": "20"})
    assert changed.max_file_bytes == 20 * 2**20
