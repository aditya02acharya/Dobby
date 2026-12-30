"""The pages people read first say what the compose files and the code really do."""

import ast
import re
from pathlib import Path

import pytest
from fastapi import FastAPI

from dobby.gateway.presets import PRESETS
from dobby.organisation.preferences import first_settings

ROOT = Path(__file__).parents[3]
PAGES = [
    ROOT / "README.md",
    ROOT / "CONTRIBUTING.md",
    ROOT / "docs" / "ARCHITECTURE.md",
    ROOT / "docs" / "OPERATIONS.md",
    ROOT / "docs" / "SECURITY.md",
]
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^#+ (.+)$", re.MULTILINE)
_ROUTE = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/[^`?]*)[^`]*`")
_VARIABLE = re.compile(r"\$\{([A-Z_]+)")


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _settings_offered() -> list[str]:
    lines = _read(".env.example").splitlines()
    return [line.partition("=")[0] for line in lines if line and not line.startswith("#")]


def _volumes() -> list[str]:
    """The names under the top-level `volumes:` of compose.yaml."""
    block = _read("compose.yaml").split("\nvolumes:\n")[1]
    return re.findall(r"^  ([\w-]+):", block, re.MULTILINE)


def _anchors(page: str) -> set[str]:
    """Headings as GitHub turns them into addresses."""
    headings = (heading.strip().lower() for heading in _HEADING.findall(page))
    return {re.sub(r"[^\w\- ]", "", heading).replace(" ", "-") for heading in headings}


def test_the_readme_explains_every_setting_that_is_offered() -> None:
    readme = _read("README.md")
    table = readme.split("## Settings")[1].split("\n## ")[0]

    missing = [name for name in _settings_offered() if f"`{name}`" not in table]

    assert _settings_offered(), "the example file offers nothing"
    assert not missing


@pytest.mark.parametrize("file", ["compose.yaml", "compose.proxy.yaml"])
def test_the_readme_names_every_variable_that_compose_reads(file: str) -> None:
    readme = _read("README.md")

    unexplained = sorted({name for name in _VARIABLE.findall(_read(file)) if name not in readme})

    assert not unexplained


@pytest.mark.parametrize("page", ["README.md", ".env.example"])
def test_every_gateway_preset_is_named_where_people_choose_one(page: str) -> None:
    text = _read(page)

    assert not [key for key in PRESETS if key not in text]


@pytest.mark.parametrize("page", ["docs/ARCHITECTURE.md", "docs/OPERATIONS.md"])
def test_the_volumes_are_called_what_compose_calls_them(page: str) -> None:
    text = _read(page)

    assert not [name for name in _volumes() if f"`{name}`" not in text]


def test_the_architecture_names_no_volume_that_does_not_exist() -> None:
    sentence = next(
        line for line in _read("docs/ARCHITECTURE.md").splitlines() if line.startswith("Volumes: ")
    )
    named = re.findall(r"`([\w-]+)`", sentence.split(". A backup is")[0])

    assert set(named) == set(_volumes())


def test_packages_import_only_from_their_own_group_and_those_below() -> None:
    drawing = _read("docs/ARCHITECTURE.md").split("## Backend packages")[1].split("```")[1]
    groups = [re.findall(r"(\w+)/ ", group) for group in drawing.strip().split("\n\n")]
    height = {name: -number for number, group in enumerate(groups) for name in group}
    package = ROOT / "backend" / "dobby"

    upwards = [
        f"{file.relative_to(package)} imports {used}"
        for name in height
        for file in (package / name).rglob("*.py")
        for used in _packages_used(file)
        if height.get(used, 0) > height[name]
    ]

    assert set(height) == {file.parent.name for file in package.glob("*/__init__.py")}
    # A command of its own, which starts everything as the API and the worker do.
    assert upwards == ["gateway/check.py imports services"]


def _packages_used(file: Path) -> set[str]:
    nodes = ast.walk(ast.parse(file.read_text(encoding="utf-8")))
    modules = [node.module or "" for node in nodes if isinstance(node, ast.ImportFrom)]
    return {module.split(".")[1] for module in modules if module.startswith("dobby.")}


def test_the_readme_says_what_a_new_installation_may_spend() -> None:
    first = first_settings()

    paragraph = _read("README.md").split("look at what Dobby may spend")[1].split("\n\n")[0]

    assert f"${first.defaults.budget_usd} " in paragraph
    assert f"{first.defaults.working_minutes} minutes" in " ".join(paragraph.split())
    assert f"${first.organisation.max_job_usd}," in paragraph
    assert f"${first.organisation.max_day_usd} a day" in " ".join(paragraph.split())


def test_the_architecture_lists_the_routes_that_there_are(app: FastAPI) -> None:
    table = _read("docs/ARCHITECTURE.md").split("## HTTP API")[1].split("### Event types")[0]
    listed = {(method, _shape(f"/api{path}")) for method, path in _ROUTE.findall(table)}

    offered = {
        (method.upper(), _shape(path))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }

    assert listed == offered


def _shape(path: str) -> str:
    """The page shortens the names of parameters, so only their places count."""
    return re.sub(r"{[^}]*}", "{}", path)


def _leads_somewhere(page: Path, link: str) -> bool:
    path, _, anchor = link.partition("#")
    target = (page.parent / path).resolve() if path else page
    if not target.exists():
        return False
    if not anchor or target.suffix != ".md":
        return True
    return anchor in _anchors(target.read_text(encoding="utf-8"))


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_links_between_the_pages_lead_somewhere(page: Path) -> None:
    links = _LINK.findall(page.read_text(encoding="utf-8"))
    ours = [link for link in links if not link.startswith(("http://", "https://", "mailto:"))]

    assert not [link for link in ours if not _leads_somewhere(page, link)]
