import shutil
from pathlib import Path

import pytest

SHELF = Path(__file__).parents[2] / "shelf"


@pytest.fixture
def shelf(tmp_path: Path) -> Path:
    """A folder with the command and the shelf where the image has them, and short libraries."""
    (tmp_path / "bin").mkdir()
    shutil.copy(SHELF / "inline-libs", tmp_path / "bin")
    (tmp_path / "shelf").mkdir()
    shutil.copy(SHELF / "libraries.json", tmp_path / "shelf")
    shutil.copy(SHELF / "page" / "phrases.json", tmp_path / "shelf")
    (tmp_path / "shelf" / "dobby.js").write_text("var dobby = '\\1 <!-- record x.json as x -->'")
    (tmp_path / "shelf" / "dobby.css").write_text("p{color:red}")
    return tmp_path
