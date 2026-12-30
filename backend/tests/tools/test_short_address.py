import pytest

from dobby.tools.reading import _short_address


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        (
            "https://www.velmora.example/city/electric-buses",
            "velmora.example/…/electric-buses",
        ),
        ("https://example.com/", "example.com"),
        ("https://user:secret@example.com/a?q=1#x", "example.com/a"),
        ("https://[broken/a", "https://[broken/a"),
        ("example.org/a/report.pdf", "example.org/a/report.pdf"),
        (
            "https://a-very-long-name.of.a-site.example.org/x/y/a-very-long-last-part-of-it.html",
            "…e.of.a-site.example.org/…/a-very-long-l…",
        ),
    ],
)
def test_an_address_fits_into_one_line(url: str, shown: str) -> None:
    assert _short_address(url) == shown
    assert len(shown) <= 42
