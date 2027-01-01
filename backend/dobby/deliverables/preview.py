"""Prepares a page for Dobby's preview. The file that a person downloads never contains this."""

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from dobby.core.preview_policy import FRAME, policy

OWN = "http://localhost"  # where the sandbox serves a page from
AS_SHOWN: Mapping[str, Any]
"""How the browser in the sandbox opens a page the way the web app shows it: fields of its
`BrowseRequest`. The file itself is not touched."""

# The possessive repetition never goes back: over many comments that would take for ever.
_START = re.compile(
    rb"(?:\xef\xbb\xbf)?(?>\s+|<!--.*?-->)*+<!doctype[^>]*>", re.IGNORECASE | re.DOTALL
)

_LEAVES = ("https:", "tel:", "mailto:")
_LONGEST = 2_000  # characters of an address
_MOST = 5_000  # addresses of one page


def prepared(page: bytes) -> bytes:
    """The page with a script before everything else in it: see `preview.js`."""
    start = _START.match(page)
    end = start.end() if start else 0  # without a doctype there is nothing to stay behind
    return page[:end] + f"<script>{script()}</script>".encode() + page[end:]


def leads_to(page: bytes) -> list[str]:
    """The addresses outside that links in the page itself lead to, as they are written there. The
    web app opens these and no others, so that a script cannot make one up from what it knows."""
    root = etree.fromstring(page, etree.HTMLParser(encoding="utf-8", huge_tree=True))
    if root is None:  # there is nothing in it
        return []
    links = root.xpath('(//a | //area)/@*[name() = "href" or name() = "xlink:href"]')
    written = dict.fromkeys(str(link).strip() for link in links)
    outside = [
        link for link in written if len(link) <= _LONGEST and link.lower().startswith(_LEAVES)
    ]
    return outside[:_MOST]


@cache
def script() -> str:
    return Path(__file__).with_name("preview.js").read_text(encoding="utf-8")


AS_SHOWN = {"view": "preview", "policy": policy(OWN), "frame": FRAME, "script": script()}
