from pathlib import Path

import pytest

from dobby.core.config import Settings
from dobby.services import build_services


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    token = tmp_path / "token"
    token.write_text("sandbox-token\n")
    monkeypatch.setenv("DOBBY_BLOB_DIR", "/data/blobs")
    monkeypatch.setenv("DOBBY_ALLOWED_HOSTS", '["dobby.example"]')
    monkeypatch.setenv("DOBBY_SANDBOX_TOKEN_FILE", str(token))
    monkeypatch.setenv("DOBBY_MODEL", "some/model")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-123456")
    monkeypatch.setenv("TAVILY_API_KEY", "")  # what Compose passes for a variable nobody set
    settings = Settings()
    assert settings.blob_dir == Path("/data/blobs")
    assert settings.allowed_hosts == ["dobby.example"]
    assert settings.read_sandbox_token() == "sandbox-token"
    assert settings.model == "some/model"
    assert settings.tavily_api_key is None
    assert {"sk-or-123456", "sandbox-token"} <= set(settings.secrets())
    assert "sk-or-123456" not in repr(settings)


def test_starting_before_the_sandbox_wrote_its_token_is_fine(tmp_path: Path):
    token = tmp_path / "token"
    settings = Settings(sandbox_token_file=token)
    build_services(settings)
    assert settings.read_sandbox_token() is None
    token.write_text("written-later\n")
    assert settings.read_sandbox_token() == "written-later"
