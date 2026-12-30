"""Which changed files are nobody's work: caches that programs leave behind, and what Dobby lays
down for a moment itself."""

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
SCRATCH = ".work-"  # begins the name of what is there only while Dobby compares or packs
_LOCK_PREFIXES = (".~lock.", "~$")  # LibreOffice and Word mark a file that is open


def without_noise(files: Sequence[ChangedFile]) -> list[ChangedFile]:
    return [file for file in files if not _is_noise(PurePosixPath(file.path))]


def _is_noise(path: PurePosixPath) -> bool:
    return (
        not _FOLDERS.isdisjoint(path.parts)
        or path.suffix in _ENDINGS
        or path.name.startswith(_LOCK_PREFIXES)
        or path.parts[0].startswith(SCRATCH)
    )
