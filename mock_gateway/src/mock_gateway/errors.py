"""Provider errors in the shape OpenRouter and OpenAI clients both understand."""

from collections.abc import Mapping
from typing import Any


class GatewayError(Exception):
    """An error the gateway answers with. `status` may be 200: some gateways really do that."""

    def __init__(
        self,
        status: int,
        message: str,
        *,
        error_type: str = "invalid_request",
        code: int | str | None = None,
        param: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.error_type = error_type
        self.code = status if code is None else code
        self.param = param
        self.headers = dict(headers or {})

    def detail(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "type": self.error_type,
            "param": self.param,
            "metadata": {"error_type": self.error_type},
        }

    def body(self) -> dict[str, Any]:
        return {"error": self.detail()}


def bad_request(message: str, param: str | None = None) -> GatewayError:
    return GatewayError(400, message, param=param)
