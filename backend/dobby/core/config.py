"""Settings read once from the environment when a process starts.

What people change while Dobby runs (budgets, permissions, models) lives in the database instead:
see `dobby.organisation.preferences`.
"""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every field is read from `DOBBY_<NAME>` unless it names its own variable."""

    model_config = SettingsConfigDict(
        env_prefix="DOBBY_",
        env_ignore_empty=True,  # Compose passes unset variables as empty strings
        extra="ignore",
        frozen=True,
        populate_by_name=True,
    )

    # Storage
    database_url: SecretStr = Field(
        default=SecretStr("postgresql://dobby:dobby@localhost:5432/dobby"),
        description="Postgres connection URL.",
    )
    blob_dir: Path = Field(
        default=Path(".local/blobs"), description="Where file contents are kept, named by hash."
    )
    key_file: Path = Field(
        default=Path(".local/keys/master.json"),
        description="Master key that encrypts stored credentials. Created on first start.",
    )

    # Neighbouring services
    sandbox_url: str = Field(
        default="http://sandbox:8000", description="Service that runs code and renders files."
    )
    sandbox_token: SecretStr | None = Field(
        default=None, description="Shared token for the sandbox. Overrides `sandbox_token_file`."
    )
    sandbox_token_file: Path | None = Field(
        default=None, description="File that holds the sandbox token."
    )
    searxng_url: str | None = Field(default=None, description="SearXNG, for search without a key.")

    # HTTP
    host: str = Field(default="127.0.0.1", description="Address the API listens on.")
    port: int = Field(default=8000, ge=1, le=65535, description="Port the API listens on.")
    allowed_hosts: list[str] = Field(
        default=[],
        description="Names other than localhost by which people reach Dobby, as a JSON list. "
        "Requests that use any other name are refused, which defeats DNS rebinding.",
    )
    max_upload_mb: int = Field(default=50, ge=1, le=1024, description="Largest file accepted.")
    log_level: str = Field(default="INFO", description="DEBUG, INFO, WARNING or ERROR.")

    # First gateway, so that a fresh install can work without visiting the setup page
    openrouter_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENROUTER_API_KEY"
    )
    gateway_preset: str | None = Field(default=None, description='For example "litellm".')
    gateway_url: str | None = Field(default=None, description="Base URL ending in /v1.")
    gateway_key: SecretStr | None = Field(default=None, description="API key for that gateway.")
    model: str | None = Field(default=None, description="Default model id on that gateway.")

    # Search with a key; any of these is preferred to SearXNG
    tavily_api_key: SecretStr | None = Field(default=None, validation_alias="TAVILY_API_KEY")
    exa_api_key: SecretStr | None = Field(default=None, validation_alias="EXA_API_KEY")
    brave_api_key: SecretStr | None = Field(default=None, validation_alias="BRAVE_API_KEY")

    # Email. Without a host, Dobby prepares messages but cannot send them.
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = Field(default=None, description="Address messages are sent from.")
    smtp_starttls: bool = True

    def read_sandbox_token(self) -> str | None:
        """Ask again when it is None: the sandbox writes the file when it first starts."""
        if self.sandbox_token is not None:
            return self.sandbox_token.get_secret_value()
        if self.sandbox_token_file is not None and self.sandbox_token_file.exists():
            return self.sandbox_token_file.read_text(encoding="utf-8").strip() or None
        return None

    def secrets(self) -> list[str]:
        """Values that must never appear in a log line."""
        values = (getattr(self, name) for name in type(self).model_fields)
        found = [value.get_secret_value() for value in values if isinstance(value, SecretStr)]
        if token := self.read_sandbox_token():
            found.append(token)
        return found
