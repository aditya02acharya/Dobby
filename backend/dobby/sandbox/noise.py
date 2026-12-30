"""Which changed files are nobody's work: caches that programs leave behind."""

from collections.abc import Sequence
from pathlib import PurePosixPath

from .models import ChangedFile

_FOLDERS = frozenset(
    {
        "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".ipynb_checkpoints",
        ".cache", ".config", ".local", ".npm", ".git", "node_modules", ".venv",
    }
)  # fmt: skip
_ENDINGS = frozenset({".pyc", ".pyo", ".tmp", ".swp"})
_LOCK_PREFIXES = (".~lock.", "~$")  # LibreOffice and Word mark a file that is open


def without_noise(files: Sequence[ChangedFile]) -> list[ChangedFile]:
    return [file for file in files if not _is_noise(PurePosixPath(file.path))]


def _is_noise(path: PurePosixPath) -> bool:
    return (
        not _FOLDERS.isdisjoint(path.parts)
        or path.suffix in _ENDINGS
        or path.name.startswith(_LOCK_PREFIXES)
    )
