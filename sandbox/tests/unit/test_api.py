import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message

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


@pytest.mark.parametrize(("method", "path"), [("POST", "/jobs/a/exec"), ("PUT", "/jobs/a/files/x")])
def test_a_caller_that_hangs_up_leaves_no_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    """Whatever the app raises, the server logs in full."""
    ended = asyncio.Event()

    async def endless(*_: object) -> None:
        try:
            await asyncio.Event().wait()
        finally:
            ended.set()

    app = create_app(Settings(token="t", workspaces=tmp_path))
    app.state.service.workspaces.prepare()
    monkeypatch.setattr(app.state.service.runner, "run", endless)
    body = json.dumps({"shell": "sleep 60"}).encode()
    whole = method == "POST"
    messages = [{"type": "http.request", "body": body, "more_body": not whole}]
    sent: list[Message] = []

    async def receive() -> Message:
        return messages.pop() if messages else {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    headers = [(b"authorization", b"Bearer t"), (b"content-type", b"application/json")]
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
        "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
        "query_string": b"", "headers": headers, "server": ("test", 80), "client": None,
    }  # fmt: skip
    asyncio.run(asyncio.wait_for(app(scope, receive, send), 10))
    assert sent[0]["status"] == 499
    assert ended.is_set() == whole
