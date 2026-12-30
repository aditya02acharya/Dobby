"""The demonstration's mail server takes letters to nobody, and no others."""

import smtplib
import socket
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from mock_gateway.app import create_app
from mock_gateway.settings import Settings


@pytest.fixture
def server() -> Generator[smtplib.SMTP]:
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    app = create_app(Settings(mail_port=port))
    with TestClient(app), smtplib.SMTP("127.0.0.1", port, timeout=10) as smtp:
        smtp.ehlo()
        smtp.mail("dobby@demonstration.example")
        yield smtp


@pytest.mark.parametrize("invented", ["clerk@velmora.example", "ann@example.com"])
def test_a_letter_to_an_invented_address_is_accepted(server: smtplib.SMTP, invented: str) -> None:
    assert server.rcpt(invented)[0] == 250
    code, said = server.data(b"Subject: Hello\r\n\r\nA line\r\n.\r\nand one after a dot\r\n")
    assert (code, b"delivered to nobody" in said) == (250, True)
    assert server.noop()[0] == 250, "the conversation goes on in step"


@pytest.mark.parametrize("real", ["a@company.com", "a@myexample.com", "a@example.com.evil.io"])
def test_an_address_that_could_be_real_is_refused(server: smtplib.SMTP, real: str) -> None:
    code, said = server.rcpt(real)
    assert (code, b"only invented addresses" in said) == (550, True)
    assert server.docmd("DATA")[0] == 503


def test_without_a_port_there_is_no_mail_server() -> None:
    with TestClient(create_app(Settings())) as client:
        assert client.get("/health").status_code == 200
