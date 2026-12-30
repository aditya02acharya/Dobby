"""The audit against the specification names only tests, checks and files that there are."""

import re
from pathlib import Path

from dobby.checks.catalogue import REGISTRY

ROOT = Path(__file__).parents[3]
AUDIT = (ROOT / "docs" / "SPEC-AUDIT.md").read_text(encoding="utf-8")


def test_every_test_and_check_it_names_exists() -> None:
    files = (ROOT / "backend" / "tests").rglob("test_*.py")
    tests = {name for file in files for name in re.findall(r"def test_(\w+)", file.read_text())}
    named = set(re.findall(r"`([a-z]+_[a-z0-9_]*[a-z0-9])`", AUDIT))
    assert len(named) > 100
    assert named - tests - {checker.key for checker in REGISTRY} == set()


def test_every_file_it_names_exists() -> None:
    package = ROOT / "backend" / "dobby"
    named = set(re.findall(r"`([a-z_]+/[\w/.-]*)`", AUDIT)) - {"backend/dobby/"}
    assert len(named) > 40
    assert [path for path in sorted(named) if not (package / path).exists()] == []
