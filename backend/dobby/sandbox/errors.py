"""Why the sandbox did not do what was asked.

`SandboxRefused` and its subclasses are about the request: the caller, often a model, can put it
right. `SandboxUnavailable` is about the service: nothing was learned about the work itself, so a
check that meets it could not be run, which is different from having failed.
"""

from typing import ClassVar

from dobby.core.errors import DobbyError, Unavailable


class SandboxUnavailable(Unavailable):
    code: ClassVar[str] = "sandbox_unavailable"


class SandboxRefused(DobbyError):
    code: ClassVar[str] = "sandbox_refused"
    status: ClassVar[int] = 422


class SandboxFileMissing(SandboxRefused):
    code: ClassVar[str] = "sandbox_file_missing"
    status: ClassVar[int] = 404


class SandboxTooLarge(SandboxRefused):
    code: ClassVar[str] = "sandbox_too_large"
    status: ClassVar[int] = 413


class CouldNotProcess(SandboxRefused):
    """A broken or unsupported file, a wrong cell or a time limit. `detail["log"]` may say more."""

    code: ClassVar[str] = "could_not_process"
