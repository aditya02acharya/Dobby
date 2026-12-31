"""The build takes the fonts that were chosen, and no others."""

import io
import runpy
import urllib.request
from pathlib import Path

import pytest

FONTS = Path(__file__).parents[2] / "fonts"


def test_another_file_stops_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"another font"))
    fetch = runpy.run_path(str(FONTS / "fetch.py"))
    with pytest.raises(SystemExit, match=r"Anton-Regular\.ttf is not the file that was chosen"):
        fetch["main"](FONTS / "display.toml", tmp_path / "fonts")
    assert not list((tmp_path / "fonts").iterdir())
