import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer, call, use
from mock_gateway.settings import Settings
from mock_gateway.testing import running_gateway

SEARCH = {
    "type": "object",
    "properties": {"query": {"type": "string"}, "count": {"type": "integer"}},
    "required": ["query"],
}
OPEN = {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}


def chat_tool(name: str, parameters: dict[str, Any], strict: bool = False) -> dict[str, Any]:
    function = {"name": name, "description": f"{name} things", "parameters": parameters}
    return {"type": "function", "function": {**function, "strict": strict}}


TOOLS = [chat_tool("search", SEARCH), chat_tool("open", OPEN)]


def chat(model: str, text: str = "Hello", **extra: Any) -> dict[str, Any]:
    return {"model": model, "messages": [{"role": "user", "content": text}], **extra}


class Client:
    """Speaks raw HTTP, so tests see exactly what is on the wire."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.http = httpx2.Client(base_url=url, timeout=30, trust_env=False)

    def chat(self, body: dict[str, Any]) -> httpx2.Response:
        return self.http.post("/v1/chat/completions", json=body)

    def responses(self, body: dict[str, Any]) -> httpx2.Response:
        return self.http.post("/v1/responses", json=body)

    def chunks(self, body: dict[str, Any]) -> list[Any]:
        """Decoded data lines of a chat stream; the end marker stays the string "[DONE]"."""
        return events(self.chat({**body, "stream": True}).text)


def events(text: str) -> list[Any]:
    data = [line.removeprefix("data: ") for line in text.splitlines() if line.startswith("data: ")]
    return [item if item == "[DONE]" else json.loads(item) for item in data]


def research(request: ModelRequest) -> Reply:
    """The README's example scenario."""
    if request.wants("title"):
        return answer(request, title="Electric buses in Velmora")
    if request.wanted_schema:
        return answer(request)
    search = request.offers("search", "web_search")
    if search and not request.results(search):
        return use(request, search, query="Velmora electric buses in service")
    found = request.results("search", "web_search")[0].data["results"]
    if not request.results("open"):
        return Reply(calls=tuple(call(request, "open", url=page["url"]) for page in found[:2]))
    return Reply(text="104 electric buses carried passengers in September 2026.")


@pytest.fixture(scope="session")
def relay_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("relay")


@pytest.fixture(scope="session")
def client(relay_dir: Path) -> Iterator[Client]:
    settings = Settings(
        slow_seconds=1.0, relay_dir=relay_dir, relay_keepalive=0.3, relay_timeout=10
    )
    extra = [Model("mock/research", "Research", "", research)]
    with running_gateway(settings, extra) as url:
        yield Client(url)


@pytest.fixture
def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The OpenAI SDK reads proxy settings; the gateway under test is local."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
