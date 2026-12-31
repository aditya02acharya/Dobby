"""How LibreOffice is started, with a stand-in for it: the real one fails only now and then."""

import subprocess
import sys
from collections.abc import Generator
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest

WORKERS = Path(__file__).parents[2] / "workers"


class _NoConnect(Exception):
    pass


@pytest.fixture
def office(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[Any]:
    """The module, which connects as soon as the stand-in has written that it is ready."""
    ready = tmp_path / "ready"

    def resolve(_: str) -> str:
        if not ready.exists():
            raise _NoConnect
        return "context"

    uno = MagicMock()
    services = uno.getComponentContext.return_value.ServiceManager
    services.createInstanceWithContext.return_value.resolve = resolve
    beans, connection = ModuleType("beans"), ModuleType("connection")
    monkeypatch.setattr(beans, "PropertyValue", MagicMock, raising=False)
    monkeypatch.setattr(connection, "NoConnectException", _NoConnect, raising=False)
    for name, module in {
        "uno": uno,
        "com.sun.star.beans": beans,
        "com.sun.star.connection": connection,
        **{part: ModuleType(part) for part in ("com", "com.sun", "com.sun.star")},
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.syspath_prepend(str(WORKERS))
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "office", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    yield import_module("office")
    sys.modules.pop("office", None)


def _stand_in(folder: Path, fails: int) -> None:
    program = folder / "soffice"
    program.write_text(
        f"""#!/bin/sh
echo x >> {folder}/starts
[ $(wc -l < {folder}/starts) -le {fails} ] && exit 81
touch {folder}/ready
exec sleep 30
"""
    )
    program.chmod(0o755)


def test_it_is_started_again_when_it_ends_at_once(office: Any, tmp_path: Path) -> None:
    _stand_in(tmp_path, fails=2)
    running, context = office._start(tmp_path / "profile")
    try:
        assert context == "context"
        assert running.poll() is None
    finally:
        office._end(running)


def test_one_that_never_starts_says_how_it_ended(office: Any, tmp_path: Path) -> None:
    _stand_in(tmp_path, fails=99)
    with pytest.raises(office.Unusable, match="it ended with 81"):
        office._start(tmp_path / "profile")
    assert len((tmp_path / "starts").read_text().splitlines()) == 3
    assert subprocess.run(["pgrep", "-f", str(tmp_path / "soffice")]).returncode != 0
