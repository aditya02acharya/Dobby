"""Projects handed over as a zip: what is taken, what is refused, and what they need."""

import io
import tomllib
import zipfile
from pathlib import Path

import pytest

from dobby.core.errors import Invalid, NotFound
from dobby.sources.extraction.installed import PACKAGES
from dobby.sources.extraction.needed import missing_packages
from dobby.sources.projects import Locked, cleaned, open_project, read_member
from tests.support.documents import zipped

_SANDBOX = Path(__file__).parents[3] / "sandbox"


@pytest.fixture
def store(tmp_path):
    def write(data: bytes) -> Path:
        path = tmp_path / "project"
        path.write_bytes(data)
        return path

    return write


def test_a_project_is_described_without_what_programs_make_again(store):
    path = store(
        zipped(
            {
                "shop/manage.py": "import django",
                "shop/shop/views.py": "x = 1",
                "shop/web/app.ts": "let x",
                "shop/tests/test_views.py": "def test(): pass",
                "shop/.env": "A=1",
                "shop/node_modules/left/index.js": "x" * 100,
                "shop/.git/HEAD": "ref",
                "shop\\notes.txt": "from Windows",
                "shop/.DS_Store": "x",
            }
        )
    )
    project = open_project(path)
    assert [member.path for member in project.members] == [
        "shop/.env",
        "shop/manage.py",
        "shop/notes.txt",
        "shop/shop/views.py",
        "shop/tests/test_views.py",
        "shop/web/app.ts",
    ]
    assert project.left_out == ("node_modules", ".git")
    assert project.languages == ("Python", "TypeScript")
    assert project.entry_points == ("shop/manage.py",)
    assert project.tests
    assert read_member(path, "shop/notes.txt") == b"from Windows"
    assert read_member(path, "shop/manage.py", most=6) == b"import"
    with pytest.raises(NotFound):
        read_member(path, "shop/.git/HEAD")
    with zipfile.ZipFile(io.BytesIO(cleaned(path))) as copy:
        assert set(copy.namelist()) == {member.path for member in project.members}
        assert copy.read("shop/.env") == b"A=1"


def test_a_project_with_nothing_to_leave_out_is_handed_on_as_it_is(store):
    data = zipped({"app.py": "x = 1", "docs/": ""})
    assert cleaned(store(data)) == data


@pytest.mark.parametrize(
    ("data", "words"),
    [
        (zipped({"../x": "a"}), "“../x” in it leads out of its own folder"),
        (zipped({"a/../../x": "a"}), "leads out of its own folder"),
        (zipped({"/etc/passwd": "a"}), "leads out of its own folder"),
        (zipped({"C:\\x": "a"}), "leads out of its own folder"),
        (zipped({}, links={"current": "/etc"}), "“current” in it is a link"),
        (zipped({f"{n}.txt": "" for n in range(5_001)}), "holds 5,001 files"),
        (zipped({"zeros": bytes(30_000_000)}), "unpacks to far more"),
        (b"PK\x03\x04 and no more", "damaged"),
    ],
)
def test_a_dangerous_zip_is_refused_in_words(store, data, words):
    with pytest.raises(Invalid, match="zip") as refusal:
        open_project(store(data))
    assert words in refusal.value.message


def test_what_is_left_out_cannot_stop_a_project(store):
    """`node_modules/.bin` is full of links, and there are far more files in it than we take."""
    many = {f"node_modules/{n}.js": "" for n in range(6_000)}
    data = zipped({"app.js": "x", **many}, links={"node_modules/.bin/tool": "../tool"})
    assert [member.path for member in open_project(store(data)).members] == ["app.js"]


def test_a_file_that_lies_about_its_size_is_damaged_and_no_more(store):
    data = zipped({"a.txt": "a" * 5_000})
    lying = data.replace((5_000).to_bytes(4, "little"), (10).to_bytes(4, "little"))
    path = store(lying)
    assert open_project(path).members[0].size_bytes == 10
    with pytest.raises(Invalid, match="damaged"):
        read_member(path, "a.txt")


def test_a_zip_with_a_password_says_so(store):
    data = bytearray(zipped({"a.txt": "a"}))
    data[6] |= 1  # in the file's own header, and in the list of contents
    data[data.index(b"PK\x01\x02") + 8] |= 1
    with pytest.raises(Locked, match="password"):
        open_project(store(bytes(data)))


# --- What it needs ------------------------------------------------------------------


def needs(store, files: dict[str, str]) -> list[str]:
    return missing_packages(open_project(store(zipped(files))), files)


@pytest.mark.parametrize(
    ("files", "missing"),
    [
        (
            {
                "requirements.txt": "# web\nDjango>=5 ; python_version > '3'\npandas\n-r more.txt\n"
                "PyYAML==6\nblack\ngit+https://a.example/x.git\n",
                "manage.py": "import celery",
            },
            ["Django"],  # what is stated counts, and not what is imported besides
        ),
        ({"pyproject.toml": '[project]\ndependencies = ["flask[x]~=3"]', "a.py": ""}, ["flask"]),
        (
            {"pyproject.toml": '[tool.poetry.dependencies]\npython = "*"\nredis = "5"', "a.py": ""},
            ["redis"],
        ),
        ({"pyproject.toml": "[[[", "a.py": "import numpy, os, helper", "helper.py": ""}, []),
        ({"a/b.py": "import django.db\nfrom PIL import Image\nfrom . import c"}, ["Django"]),
        ({"broken.py": "import redis\ndef x(:"}, ["redis"]),
        (
            {
                "package.json": '{"dependencies": {"react": "19"}, "devDependencies": '
                '{"vitest": "4", "eslint": "9", "@types/node": "24"}}',
                "a.ts": "",
            },
            ["react", "vitest"],
        ),
        ({"main.go": "package main"}, ["Go"]),
        ({"a.py": "import json"}, []),
        ({"notes.txt": "hello"}, []),
    ],
)  # fmt: skip
def test_what_a_project_needs_and_the_sandbox_lacks(store, files, missing):
    assert needs(store, files) == missing


def test_the_list_of_packages_is_the_one_of_the_sandbox():
    stated = tomllib.loads((_SANDBOX / "pyproject.toml").read_text())["dependency-groups"]["agent"]
    wanted = {line.partition("==")[0].partition("[")[0] for line in stated}
    locked = tomllib.loads((_SANDBOX / "uv.lock").read_text())["package"]
    by_name = {each["name"]: each for each in locked}
    missing = wanted - PACKAGES
    assert not missing, f"Add these to `installed.py`: {sorted(missing)}"
    known = {
        name
        for name in PACKAGES
        for each in by_name.get(name, {}).get("dependencies", [])
        if each["name"] not in PACKAGES and "marker" not in each
    }
    assert not known, f"What these need is not in `installed.py`: {sorted(known)}"
    gone = PACKAGES - by_name.keys()
    assert not gone, f"The sandbox does not have these any more: {sorted(gone)}"


def test_a_zip_packed_on_windows_is_unpacked_under_the_paths_that_are_shown(store):
    path = store(zipped({"shop\\src\\app.py": "x = 1"}))
    assert [member.path for member in open_project(path).members] == ["shop/src/app.py"]
    with zipfile.ZipFile(io.BytesIO(cleaned(path))) as copy:
        assert [entry.orig_filename for entry in copy.infolist()] == ["shop/src/app.py"]


def test_a_damaged_file_among_what_is_cleaned_is_said_in_words(store):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:  # not packed, so that the words can be found
        archive.writestr(".git/HEAD", "x")
        archive.writestr("a.txt", "some words")
    path = store(data.getvalue().replace(b"some words", b"other word"))
    with pytest.raises(Invalid, match=r"“a.txt” in this zip"):
        cleaned(path)
