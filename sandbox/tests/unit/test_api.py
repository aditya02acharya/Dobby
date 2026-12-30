from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dobby_sandbox.app import create_app
from dobby_sandbox.settings import Settings


def test_a_crash_is_reported_in_the_shape_of_every_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(Settings(token="t", workspaces=tmp_path))
    monkeypatch.setattr(app.state.service, "workspaces", None)
    client = TestClient(app, raise_server_exceptions=False, headers={"Authorization": "Bearer t"})
    response = client.get("/jobs/a/files")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
