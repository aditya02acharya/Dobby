"""Which mail server is used while the demonstration runs."""

import pytest

from dobby.actions.mail import Mailer, demonstration_mail
from dobby.core.config import Settings

DEMO = Settings(
    gateway_preset="demo",
    demo_gateway_url="http://mock-gateway:9000",
    smtp_host=None,
    smtp_from=None,
    smtp_starttls=True,
)


def test_the_demonstration_uses_the_server_it_brings() -> None:
    used = demonstration_mail(DEMO)
    assert (used.smtp_host, used.smtp_port, used.smtp_starttls) == ("mock-gateway", 2525, False)
    assert Mailer(used).ready


def test_a_mail_server_of_ones_own_is_never_replaced() -> None:
    own = DEMO.model_copy(update={"smtp_host": "mail.own.example", "smtp_from": "me@own.example"})
    assert demonstration_mail(own) == own


def test_the_preset_may_be_written_in_any_case() -> None:
    assert Mailer(demonstration_mail(DEMO.model_copy(update={"gateway_preset": " Demo"}))).ready


@pytest.mark.parametrize("address", ["https://real.example/v1", "ftp://no address"])
def test_a_real_gateway_beside_the_preset_ends_the_demonstration(address: str) -> None:
    real = DEMO.model_copy(update={"gateway_url": address})
    assert not Mailer(demonstration_mail(real)).ready


def test_without_the_demonstration_email_stays_off() -> None:
    real = DEMO.model_copy(update={"gateway_preset": "openrouter"})
    assert not Mailer(demonstration_mail(real)).ready
