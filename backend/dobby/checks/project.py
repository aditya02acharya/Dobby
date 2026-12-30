"""A software deliverable as a set of files, and which of them are tests."""

import io
import json
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from .nature import PROGRAMS
from .opening import suffix

_LARGEST = 100 * 1024 * 1024
_SKIP = ("node_modules/", ".git/", "__pycache__/", ".venv/", "__MACOSX/")
_TEST_FILE = re.compile(
    r"(?:^|/)(?:test_[^/]+\.py|[^/]+_test\.(?:py|go))$|\.(?:test|spec)\.[cm]?[jt]sx?$"
)
_SCRIPTS = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")
_TEST_NAME = re.compile(
    r"^\s*(?:async\s+)?def (test_\w+)|\b(?:it|test)\(\s*[\"'`]([^\"'`]+)", re.MULTILINE
)
_LONGEST_LISTED = 200_000  # bytes; longer files are data, or made by a program


@dataclass(frozen=True)
class Project:
    files: Mapping[str, bytes]  # by path

    @classmethod
    def read(cls, filename: str, data: bytes) -> Project:
        if suffix(filename) != ".zip":
            return cls({PurePosixPath(filename).name: data})
        files = {}
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            entries = [each for each in package.infolist() if not each.is_dir()]
            if sum(each.file_size for each in entries) > _LARGEST:
                raise ValueError("The archive unpacks to more than 100 MB.")
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if path.is_absolute() or ".." in path.parts or _skipped(entry.filename):
                    continue
                files[str(path)] = package.read(entry)
        return cls(_without_common_folder(files))

    def text(self, path: str) -> str:
        return self.files[path].decode("utf-8", "replace")

    @property
    def listing(self) -> str:
        """Every file that can be read, for a reviewer."""
        return "\n\n".join(
            f"## File {path}\n\n{self.text(path)}"
            for path, data in self.files.items()
            if len(data) <= _LONGEST_LISTED and b"\0" not in data
        )

    @property
    def code(self) -> list[str]:
        return [path for path in self.files if suffix(path) in PROGRAMS]

    @property
    def test_files(self) -> list[str]:
        return [path for path in self.code if _TEST_FILE.search(path)]

    @property
    def test_names(self) -> set[str]:
        return {
            match[1] or match[2]
            for path in self.test_files
            for match in _TEST_NAME.finditer(self.text(path))
        }

    @property
    def test_commands(self) -> list[str]:
        """How to run the tests that the project has."""
        commands = []
        if any(path.endswith(".py") for path in self.test_files):
            commands.append("python -m pytest -q -p no:cacheprovider")
        if any(suffix(path) in _SCRIPTS for path in self.test_files):
            declared = self._npm_scripts().get("test", "no test specified")
            own = "no test specified" not in declared
            commands.append("npm test --silent" if own else "node --test")
        documented = [
            path
            for path in self.code
            if path.endswith(".py") and re.search(r"^\s*>>> ", self.text(path), re.MULTILINE)
        ]
        if documented and not commands:
            commands.append("python -m doctest -v " + " ".join(f"'{path}'" for path in documented))
        return commands

    @property
    def entry(self) -> str | None:
        """The Python file somebody would start."""
        python = [
            path for path in self.code if path.endswith(".py") and path not in self.test_files
        ]
        for name in ("main.py", "app.py", "cli.py", "__main__.py"):
            for path in python:
                if PurePosixPath(path).name == name:
                    return path
        return python[0] if len(python) == 1 else None

    @property
    def start_page(self) -> str | None:
        pages = [path for path in self.files if suffix(path) in {".html", ".htm"}]
        named = [path for path in pages if PurePosixPath(path).stem == "index"]
        return min(named or pages, key=lambda path: path.count("/"), default=None)

    @property
    def reading(self) -> str:
        """READMEs and other notes for people."""
        return "\n".join(
            self.text(path) for path in self.files if suffix(path) in {".md", ".txt", ".rst"}
        )

    def _npm_scripts(self) -> dict[str, str]:
        if "package.json" not in self.files:
            return {}
        try:
            scripts = json.loads(self.files["package.json"]).get("scripts", {})
        except ValueError, AttributeError:
            return {}
        return scripts if isinstance(scripts, dict) else {}


def _skipped(path: str) -> bool:
    return any(part in f"{path}/" for part in _SKIP)


def _without_common_folder(files: dict[str, bytes]) -> dict[str, bytes]:
    """Archives often hold one folder with everything in it."""
    tops = {path.split("/", 1)[0] for path in files if "/" in path}
    if len(tops) != 1 or any("/" not in path for path in files):
        return files
    return {path.split("/", 1)[1]: data for path, data in files.items()}
