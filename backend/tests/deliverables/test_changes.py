"""What the person can see and take of the changes to their own file."""

import subprocess
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import delete

from dobby.contract import DeliverableKind, FileOrigin
from dobby.core.canonical import sha256
from dobby.core.errors import DobbyError, NotFound
from dobby.deliverables.changes import Changes
from dobby.deliverables.pages import NotReady
from dobby.deliverables.service import Deliverables
from dobby.services import Services
from dobby.store.tables import JobFileRow
from tests.support import documents
from tests.support.buses import Desk
from tests.support.rows import job_file

PROGRAM = b"def rate(zone):\r\n    return RATES[zone]\r\n\r\nprint(rate('Z4'))"
REPAIRED = b"def rate(zone):\r\n    return RATES[zone.strip()]\r\n\r\nprint(rate('Z4'))"


class Copies:
    def __init__(self, services: Services, desk: Desk) -> None:
        self.services, self.job = services, desk.job.id
        self.original = Path()

    async def made(
        self,
        name: str,
        before: bytes,
        after: bytes,
        kind=DeliverableKind.SOFTWARE,
        how: str = "uploaded",
    ) -> str:
        """The id of a deliverable whose first version is a changed copy."""
        file = await self.services.files.intake(name, before, origin=FileOrigin(how=how))
        async with self.services.database.session() as session:
            session.add(job_file(self.job, file.id, name, "A"))
            await session.flush()
            row = await self.services.deliverables.add(
                session, self.job, kind, "Copy", name, base_file_id=file.id
            )
        await self.services.deliverables.write(self.job, row.id, after)
        self.original = self.services.blobs.path(sha256(before))
        return row.id


@pytest.fixture
def copies(services: Services, desk: Desk) -> Copies:
    return Copies(services, desk)


def git_apply(folder: Path, patch: bytes, command: str = "git apply changes.patch") -> None:
    (folder / "changes.patch").write_bytes(patch)
    subprocess.run(command.split(), cwd=folder, check=True)


async def test_a_patch_fits_the_very_bytes_that_were_given(
    services: Services, copies: Copies, changes: Changes, tmp_path: Path
):
    """Windows line ends, no line break at the end, and a name with a space."""
    copy = await copies.made("my rates.py", PROGRAM, REPAIRED)
    with pytest.raises(NotReady):
        await services.changes.read(copies.job, copy, 1)
    with pytest.raises(NotReady):
        await services.changes.patch(copies.job, copy, 1)

    assert await changes.make_waiting() == 1

    found = await services.changes.read(copies.job, copy, 1)
    assert found.against == "my rates.py"
    [file] = found.files
    assert (file.path, file.status, file.added, file.removed) == ("my rates.py", "changed", 1, 1)
    assert [line.kind for line in file.lines] == ["same", "removed", "added", "same", "same"]
    (tmp_path / "my rates.py").write_bytes(PROGRAM)
    patch = await services.blobs.get(await services.changes.patch(copies.job, copy, 1))
    git_apply(tmp_path, patch)
    assert (tmp_path / "my rates.py").read_bytes() == REPAIRED
    events = await services.events.read(0, job_id=copies.job)
    [ready] = [each for each in events if each.type == "changes.ready"]
    assert ready.data == {"deliverable_id": copy, "version": 1}
    assert await changes.make_waiting() == 0


async def test_a_patch_of_pasted_text_says_how_it_fits_a_file_of_windows(
    services: Services, copies: Copies, changes: Changes, tmp_path: Path
):
    """A paste has lost the line ends of the file that it came from."""
    copy = await copies.made("rates.py", _unix(PROGRAM), _unix(REPAIRED), how="pasted")
    await changes.make_waiting()
    patch = await services.blobs.get(await services.changes.patch(copies.job, copy, 1))
    (tmp_path / "rates.py").write_bytes(_unix(PROGRAM))
    git_apply(tmp_path, patch)
    assert (tmp_path / "rates.py").read_bytes() == _unix(REPAIRED)

    (tmp_path / "rates.py").write_bytes(PROGRAM)
    with pytest.raises(subprocess.CalledProcessError):
        git_apply(tmp_path, patch)
    [command] = [line for line in patch.decode().splitlines() if line.startswith("git -c ")]
    git_apply(tmp_path, patch, command)
    assert (tmp_path / "rates.py").read_bytes() == REPAIRED


def _unix(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


async def test_a_project_is_compared_without_what_is_made_again(
    services: Services, copies: Copies, changes: Changes, tmp_path: Path
):
    before = {
        "shop/app.py": "x = 1\n",
        "shop/old.py": "gone\n",
        "shop/logo.png": b"\0one",
        "shop/node_modules/lib.js": "not theirs",
    }
    after = {
        "shop/app.py": "x = 2\n",
        "shop/logo.png": b"\0two",
        "shop/conftest.py": "import sys\n",
    }
    copy = await copies.made("shop.zip", documents.zipped(before), documents.zipped(after))

    await changes.make_waiting()

    found = await services.changes.read(copies.job, copy, 1)
    assert [(file.path, file.status, file.runs_by_itself) for file in found.files] == [
        ("shop/app.py", "changed", False),
        ("shop/conftest.py", "added", True),
        ("shop/logo.png", "changed", False),
        ("shop/old.py", "removed", False),
    ]
    with zipfile.ZipFile(copies.original) as archive:
        archive.extractall(tmp_path)
    patch = await services.blobs.get(await services.changes.patch(copies.job, copy, 1))
    git_apply(tmp_path / "shop", patch)  # where a person stands who works on it
    assert (tmp_path / "shop/logo.png").read_bytes() == b"\0two"
    assert not (tmp_path / "shop/old.py").exists()
    assert (tmp_path / "shop/node_modules/lib.js").exists()

    members = await services.changes.files(copies.job, copy, 1)
    assert [member.path for member in members] == [
        "shop/app.py", "shop/conftest.py", "shop/logo.png",
    ]  # fmt: skip
    text = await services.changes.file(copies.job, copy, 1, "shop/app.py")
    assert text.text == "x = 2\n"
    assert (await services.changes.file(copies.job, copy, 1, "shop/logo.png")).text is None
    with pytest.raises(NotFound):
        await services.changes.file(copies.job, copy, 1, "shop/old.py")


async def test_of_a_word_file_the_words_are_compared(
    services: Services, copies: Copies, changes: Changes
):
    copy = await copies.made(
        "contract.docx",
        documents.word_saying("Payment is due within 30 days."),
        documents.word_saying("Payment is due within 14 days."),
        DeliverableKind.DOCUMENT,
    )
    await changes.make_waiting()
    [file] = (await services.changes.read(copies.job, copy, 1)).files
    assert [line.text for line in file.lines if line.kind != "same"] == [
        "Payment is due within 30 days.",
        "Payment is due within 14 days.",
    ]
    with pytest.raises(NotFound, match="no patch"):
        await services.changes.patch(copies.job, copy, 1)


async def test_only_a_changed_copy_is_compared(
    services: Services, desk: Desk, changes: Changes, worker: Deliverables
):
    row = await worker.create(desk.job.id, DeliverableKind.SOFTWARE, "Tool", "tool.py")
    await worker.write(desk.job.id, row.id, b"print(1)\n")
    assert await changes.make_waiting() == 0
    with pytest.raises(NotFound, match="not a changed copy"):
        await services.changes.read(desk.job.id, row.id, 1)
    [member] = await services.changes.files(desk.job.id, row.id, 1)
    assert (member.path, member.size_bytes) == ("tool.py", 9)
    assert (await services.changes.file(desk.job.id, row.id, 1, "tool.py")).text == "print(1)\n"


async def test_files_that_cannot_be_compared_are_not_tried_for_ever(
    services: Services, copies: Copies, changes: Changes
):
    copy = await copies.made("shop.zip", b"no zip any more", documents.zipped({"a": "b"}))
    assert await changes.make_waiting() == 1
    assert await changes.make_waiting() == 0
    with pytest.raises(DobbyError, match="could not be compared"):
        await services.changes.read(copies.job, copy, 1)


async def test_a_version_whose_original_is_gone_is_not_tried_for_ever(
    services: Services, copies: Copies, changes: Changes
):
    copy = await copies.made("rates.py", PROGRAM, REPAIRED)
    async with services.database.session() as session:
        await session.execute(delete(JobFileRow))
    await changes.make_waiting()
    assert await changes.make_waiting() == 0
    with pytest.raises(DobbyError, match="could not be compared"):
        await services.changes.read(copies.job, copy, 1)


async def test_files_of_a_project_cannot_hide_a_change(
    services: Services, copies: Copies, changes: Changes, tmp_path: Path
):
    """git takes orders from some files, and some names look like something else in a patch."""
    orders = "* -diff\n*.py -text diff=x ident\n* export-ignore\n"
    same = {".gitattributes": orders, ".gitignore": "*\n", ".gitconfig": "[core]\nx=1\n"}
    names = ["app.py", 'a\tb "c".py', "b/a/ü.py", "-x.py"]
    before = same | dict.fromkeys(names, "x = 1\n")
    after = same | dict.fromkeys(names, "x = 2 # $Id$\n") | {"new\nline.py": "x = 1\n"}
    copy = await copies.made("shop.zip", documents.zipped(before), documents.zipped(after))
    await changes.make_waiting()
    found = await services.changes.read(copies.job, copy, 1)
    assert {each.path for each in found.files} == {*names, "new\nline.py"}
    assert all(each.lines for each in found.files)
    with zipfile.ZipFile(copies.original) as archive:
        archive.extractall(tmp_path)
    git_apply(tmp_path, await services.blobs.get(await services.changes.patch(copies.job, copy, 1)))
    for name in names:
        assert (tmp_path / name).read_text() == "x = 2 # $Id$\n"
