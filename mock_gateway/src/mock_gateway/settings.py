"""Settings, read once from the environment."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

STRICTNESS = ("provider", "strict", "off")
RELAY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # also a safe directory name


@dataclass(frozen=True)
class RelayModel:
    """A relay model to list in /v1/models. Prices are USD per million tokens."""

    name: str
    input_per_million: str = "3"
    output_per_million: str = "15"

    @classmethod
    def parse(cls, text: str) -> RelayModel:
        """Read `name` or `name:input:output`."""
        parts = text.strip().split(":")
        if len(parts) not in (1, 3) or not RELAY_NAME.fullmatch(parts[0]):
            raise ValueError(
                f"Relay model {text!r} must look like 'name' or 'name:3:15', without 'relay/'"
            )
        return cls(*parts)


DEFAULT_RELAY_MODELS = (RelayModel("lead"), RelayModel("reviewer"), RelayModel("small", "0.3", "1"))


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 9000
    mail_port: int = 0  # of the mail server that delivers nothing; 0 starts none
    api_key: str = ""  # empty accepts any key except the literal "invalid"
    slow_seconds: float = 20.0  # how long mock/slow takes to answer
    relay_dir: Path = field(default_factory=lambda: Path(".local/relay"))
    relay_timeout: float = 1800.0
    relay_keepalive: float = 10.0
    relay_strictness: str = "provider"  # one of STRICTNESS
    relay_models: tuple[RelayModel, ...] = DEFAULT_RELAY_MODELS
    # Where fixture pages live in search results. "{site}" and "{path}" are filled in.
    # Empty serves them from this gateway under /web/<site>/<path>.
    fixture_url: str = ""

    def __post_init__(self) -> None:
        if self.relay_strictness not in STRICTNESS:
            raise ValueError(
                f"RELAY_STRICTNESS is {self.relay_strictness!r}; expected {', '.join(STRICTNESS)}"
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        # Compose passes a variable that is not set on the host as an empty string.
        env = {name: value for name, value in env.items() if value}
        listed = env.get("RELAY_MODELS", "")
        return cls(
            host=env.get("MOCK_HOST", cls.host),
            port=int(env.get("MOCK_PORT", cls.port)),
            mail_port=int(env.get("MOCK_MAIL_PORT", cls.mail_port)),
            api_key=env.get("MOCK_API_KEY", cls.api_key),
            slow_seconds=float(env.get("MOCK_SLOW_SECONDS", cls.slow_seconds)),
            relay_dir=Path(env.get("RELAY_DIR", ".local/relay")),
            relay_timeout=float(env.get("RELAY_TIMEOUT", cls.relay_timeout)),
            relay_keepalive=float(env.get("RELAY_KEEPALIVE", cls.relay_keepalive)),
            relay_strictness=env.get("RELAY_STRICTNESS", cls.relay_strictness),
            relay_models=tuple(RelayModel.parse(item) for item in listed.split(","))
            if listed
            else DEFAULT_RELAY_MODELS,
            fixture_url=env.get("FIXTURE_URL", cls.fixture_url),
        )
