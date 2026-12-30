"""These tests talk to a running sandbox, as the worker does. See compose.test.yaml."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
import requests

URL = os.environ.get("SANDBOX_URL", "")
TOKEN = Path("/run/dobby/token")


class Job:
    def __init__(self, session: requests.Session) -> None:
        self.id = f"test-{uuid.uuid4().hex[:12]}"
        self.url = f"{URL}/jobs/{self.id}"
        self.session = session

    def put(self, path: str, content: str | bytes) -> dict[str, Any]:
        data = content.encode() if isinstance(content, str) else content
        return self._ok(self.session.put(f"{self.url}/files/{quote(path)}", data=data))

    def get(self, path: str) -> bytes:
        response = self.session.get(f"{self.url}/files/{quote(path)}")
        response.raise_for_status()
        return response.content

    def result(self, result_id: str, name: str) -> bytes:
        response = self.session.get(f"{self.url}/results/{result_id}/{name}")
        response.raise_for_status()
        return response.content

    def files(self) -> dict[str, Any]:
        listing = self._ok(self.session.get(f"{self.url}/files"))
        return {file["path"]: file for file in listing["files"]}

    def post(self, what: str, **body: Any) -> dict[str, Any]:
        return self._ok(self.session.post(f"{self.url}/{what}", json=body, timeout=300))

    def shell(self, script: str, **body: Any) -> dict[str, Any]:
        return self.post("exec", shell=script, **body)

    def python(self, code: str, **body: Any) -> dict[str, Any]:
        return self.post("exec", argv=["python", "-c", code], **body)

    def refusal(self, what: str, **body: Any) -> tuple[int, str]:
        response = self.session.post(f"{self.url}/{what}", json=body, timeout=300)
        return response.status_code, response.json()["error"]["message"]

    @staticmethod
    def _ok(response: requests.Response) -> dict[str, Any]:
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def session() -> Iterator[requests.Session]:
    if not URL:
        pytest.skip("SANDBOX_URL is not set; run these through compose.test.yaml")
    with requests.Session() as session:
        session.headers["Authorization"] = f"Bearer {TOKEN.read_text()}"
        yield session


@pytest.fixture
def job(session: requests.Session) -> Iterator[Job]:
    job = Job(session)
    yield job
    session.delete(job.url)


@pytest.fixture
def other_job(session: requests.Session) -> Iterator[Job]:
    job = Job(session)
    yield job
    session.delete(job.url)
