"""Settings, read once from DOBBY_SANDBOX_* environment variables."""

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MB = 1024 * 1024
_PREFIX = "DOBBY_SANDBOX_"


@dataclass(frozen=True)
class Settings:
    token: str
    workspaces: Path = Path("/workspaces")
    port: int = 8070
    concurrency: int = 3
    default_timeout_s: float = 60
    max_timeout_s: float = 900
    max_output_bytes: int = 200_000  # per stream; the middle is dropped
    max_file_bytes: int = 256 * MB
    max_job_bytes: int = 2048 * MB
    min_free_bytes: int = 512 * MB  # runs are stopped before the volume fills up
    min_free_files: int = 100_000  # as above: a volume can hold only so many, even empty ones
    # Of one run, threads included. The container's `pids_limit` has to hold that many for each of
    # `concurrency` runs, and some for the service.
    max_processes: int = 400
    workspace_ttl_s: float = 72 * 3600
    result_ttl_s: float = 6 * 3600

    @property
    def scratch(self) -> Path:
        """Private temporary folders. On the volume, because /tmp takes up memory."""
        return self.workspaces / "scratch"


def load_settings(environ: Mapping[str, str] = os.environ) -> Settings:
    """Raise ValueError when no token is configured: the service never runs without one."""

    def read(name: str, default: float) -> float:
        return float(environ.get(_PREFIX + name) or default)

    base = Settings(token=_token(environ))
    return Settings(
        token=base.token,
        workspaces=Path(environ.get(_PREFIX + "WORKSPACES") or base.workspaces),
        port=int(read("PORT", base.port)),
        concurrency=int(read("CONCURRENCY", base.concurrency)),
        max_timeout_s=read("MAX_TIMEOUT_S", base.max_timeout_s),
        max_file_bytes=int(read("MAX_FILE_MB", base.max_file_bytes / MB) * MB),
        max_job_bytes=int(read("MAX_JOB_MB", base.max_job_bytes / MB) * MB),
        min_free_bytes=int(read("MIN_FREE_MB", base.min_free_bytes / MB) * MB),
        min_free_files=int(read("MIN_FREE_FILES", base.min_free_files)),
        max_processes=int(read("MAX_PROCESSES", base.max_processes)),
        workspace_ttl_s=read("WORKSPACE_TTL_HOURS", base.workspace_ttl_s / 3600) * 3600,
    )


def _token(environ: Mapping[str, str]) -> str:
    if token := environ.get(_PREFIX + "TOKEN", "").strip():
        return token
    location = environ.get(_PREFIX + "TOKEN_FILE", "").strip()
    if not location:
        raise ValueError(f"Set {_PREFIX}TOKEN or {_PREFIX}TOKEN_FILE.")
    path = Path(location)
    if not path.exists():
        # First start with a volume shared with the worker: agree on a token without a person.
        partial = path.with_suffix(".partial")
        partial.write_text(secrets.token_urlsafe(32))
        partial.chmod(0o444)
        partial.rename(path)
    if token := path.read_text().strip():
        return token
    raise ValueError(f"The token file {path} is empty.")
