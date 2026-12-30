"""Signatures against the examples that AWS publishes."""

from datetime import UTC, datetime

import httpx2
import pytest

from dobby.gateway.sign_in.aws import Signature, service_and_region

AT = datetime(2015, 8, 30, 12, 36, tzinfo=UTC)
SECRET = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"


def signature(request: httpx2.Request) -> str:
    auth = Signature("AKIDEXAMPLE", SECRET, "", "us-east-1", "service", lambda: AT)
    signed = next(auth.auth_flow(request))
    return signed.headers["authorization"].rpartition("Signature=")[2]


@pytest.mark.parametrize(
    ("method", "url", "expected"),
    [  # get-vanilla, get-vanilla-query-order-key-case and post-vanilla of the published suite
        ("GET", "/", "5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31"),
        (
            "GET",
            "/?Param2=value2&Param1=value1",
            "b97d918cfa904a5beff61c982a1b6f458b799221646efd99d3219ec94cdf2500",
        ),
        ("POST", "/", "5da7c1a2acd57cee7505fc6676e4e544621c30862966e37dddb68e92efbe5d6b"),
    ],
)
def test_the_published_examples(method: str, url: str, expected: str) -> None:
    request = httpx2.Request(method, f"https://example.amazonaws.com{url}")
    assert signature(request) == expected


def test_the_address_says_service_and_region() -> None:
    mantle = "https://bedrock-mantle.eu-west-1.api.aws/v1"
    assert service_and_region(mantle) == ("bedrock-mantle", "eu-west-1")
    runtime = "https://bedrock-runtime.us-gov-west-1.amazonaws.com/openai/v1"
    assert service_and_region(runtime) == ("bedrock", "us-gov-west-1")
    assert service_and_region("https://bedrock-mantle.eu-west-1.api.aws.evil.example") == ("", "")
