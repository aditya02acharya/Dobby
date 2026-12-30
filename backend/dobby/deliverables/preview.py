"""Prepares a page for Dobby's preview. The file that a person downloads never contains this."""

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

from dobby.core.preview_policy import FRAME, policy

OWN = "http://localhost"  # where the sandbox serves a page from
AS_SHOWN: Mapping[str, Any]
"""How the browser in the sandbox opens a page the way the web app shows it: fields of its
`BrowseRequest`. The file itself is not touched."""

# The possessive repetition never goes back: over many comments that would take for ever.
_START = re.compile(
    rb"(?:\xef\xbb\xbf)?(?>\s+|<!--.*?-->)*+<!doctype[^>]*>", re.IGNORECASE | re.DOTALL
)


def prepared(page: bytes) -> bytes:
    """The page with a script before everything else in it: see `preview.js`."""
    start = _START.match(page)
    end = start.end() if start else 0  # without a doctype there is nothing to stay behind
    return page[:end] + f"<script>{script()}</script>".encode() + page[end:]


@cache
def script() -> str:
    return Path(__file__).with_name("preview.js").read_text(encoding="utf-8")


AS_SHOWN = {"view": "preview", "policy": policy(OWN), "frame": FRAME, "script": script()}
