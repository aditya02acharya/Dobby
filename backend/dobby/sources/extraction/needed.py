"""What a project needs that the sandbox does not have. There is no internet there to fetch it."""

import ast
import json
import re
import sys
import tomllib
import warnings
from collections.abc import Iterator, Mapping
from pathlib import PurePosixPath
from typing import Any

from dobby.sources.projects import Project

from .installed import PACKAGES

_MOST = 30
_REQUIREMENT = re.compile(r"\s*([A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?)")
# Where the name of a package and the name in its import differ.
_PACKAGE_OF = {
    "attr": "attrs",
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "Crypto": "pycryptodome",
    "dateutil": "python-dateutil",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "PyMuPDF",
    "jose": "python-jose",
    "jwt": "PyJWT",
    "magic": "python-magic",
    "mpl_toolkits": "matplotlib",
    "MySQLdb": "mysqlclient",
    "PIL": "pillow",
    "pptx": "python-pptx",
    "psycopg2": "psycopg2",
    "rest_framework": "djangorestframework",
    "serial": "pyserial",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "django": "Django",
    "flask": "Flask",
}
# Programs to write with, not to run with.
_ONLY_TO_WRITE = re.compile(
    r"black|ruff|flake8.*|isort|mypy|pylint|pyright|pre-commit|setuptools|wheel|pip|uv|poetry.*|tox"
    r"|nox|twine|types-.*|coverage"
    r"|eslint.*|@eslint/.*|@typescript-eslint/.*|prettier.*|husky|lint-staged|@types/.*|stylelint.*"
)
# There is Python, Node.js and a shell. For any other language the tools themselves are missing.
_WITHOUT_TOOLS = {
    "Java": "Java",
    "Kotlin": "Kotlin",
    "Go": "Go",
    "Rust": "Rust",
    "C": "a C compiler",
    "C++": "a C++ compiler",
    "C#": ".NET",
    "Ruby": "Ruby",
    "PHP": "PHP",
    "Swift": "Swift",
    "Scala": "Scala",
    "R": "R",
    "Julia": "Julia",
    "Dart": "Dart",
    "Elixir": "Elixir",
    "Haskell": "Haskell",
}


def missing_packages(project: Project, texts: Mapping[str, str]) -> list[str]:
    """Named as the project names them. `texts` holds the files that can be read, by path."""
    main = project.languages[:1]
    wanted = [_WITHOUT_TOOLS[language] for language in main if language in _WITHOUT_TOOLS]
    if main and main[0] == "Python":
        stated = [name for path, text in texts.items() for name in _stated(path, text)]
        wanted += stated or _imported(texts)
    for path, text in texts.items():
        if PurePosixPath(path).name == "package.json":
            wanted += _of_node(text)
    own = {_plain(name) for name in _own_modules(texts)}
    missing = {
        _plain(name): name
        for name in reversed(wanted)  # so that the first way of writing it wins
        if _plain(name) not in PACKAGES | own and not _ONLY_TO_WRITE.fullmatch(name.lower())
    }
    return list(reversed(missing.values()))[:_MOST]


def package_of(module: str) -> str:
    """What to install for an import, as its makers write it."""
    return _PACKAGE_OF.get(module, module)


def _plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _stated(path: str, text: str) -> Iterator[str]:
    """What the files say in which Python projects state their packages."""
    name = PurePosixPath(path).name.lower()
    if name.startswith("requirements") and name.endswith((".txt", ".in")):
        lines = (line for line in text.splitlines() if not line.lstrip().startswith(("#", "-")))
        yield from _names(line for line in lines if "://" not in line.partition("#")[0])
    elif name in {"pyproject.toml", "pipfile"}:
        try:
            stated = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return
        yield from _names(_list(_table(stated.get("project")).get("dependencies")))
        poetry = _table(_table(stated.get("tool")).get("poetry"))
        for table in (poetry.get("dependencies"), stated.get("packages")):
            yield from (each for each in _table(table) if each != "python")


def _names(lines: Iterator[Any] | list[Any]) -> Iterator[str]:
    for line in lines:
        if isinstance(line, str) and (match := _REQUIREMENT.match(line)):
            yield match[1]


def _imported(texts: Mapping[str, str]) -> list[str]:
    found: dict[str, None] = {}
    for path, text in texts.items():
        if not path.endswith(".py"):
            continue
        for module in _imports(text):
            if module not in sys.stdlib_module_names:
                found[package_of(module)] = None
    return list(found)


def _imports(text: str) -> Iterator[str]:
    try:
        with warnings.catch_warnings(action="ignore"):
            tree = ast.parse(text)
    except SyntaxError, ValueError, RecursionError:  # as in a project that has to be repaired
        for match in re.finditer(r"^(?:import|from)\s+([A-Za-z_]\w*)", text, re.MULTILINE):
            yield match[1]
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (each.name.partition(".")[0] for each in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module.partition(".")[0]


def _own_modules(texts: Mapping[str, str]) -> set[str]:
    """Every folder and file of the project could be meant by an import."""
    paths = [PurePosixPath(path) for path in texts if path.endswith(".py")]
    return {path.stem for path in paths} | {part for path in paths for part in path.parts[:-1]}


def _of_node(text: str) -> list[str]:
    try:
        stated = _table(json.loads(text))
    except ValueError, RecursionError:
        return []
    return [*_table(stated.get("dependencies")), *_table(stated.get("devDependencies"))]


def _table(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
