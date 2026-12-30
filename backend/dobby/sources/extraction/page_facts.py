"""What a web page says about itself: title, author, publisher and dates."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from lxml.html import HtmlElement

from .dates import date_in_path, read_date
from .writer import tidy

_ARTICLE_TYPES = ("Article", "Posting", "Report", "WebPage", "Dataset", "Book", "Work", "Review")
_PUBLISHED_WORDS = ("publish", "posted", "released")


@dataclass(frozen=True)
class PageFacts:
    title: str
    author: str
    publisher: str
    published_at: datetime | None
    updated_at: datetime | None


def read_facts(page: HtmlElement, url: str) -> PageFacts:
    named = _meta(page)
    linked = _linked_data(page)
    return PageFacts(
        title=_first(named, "citation_title", "og:title", "dc.title") or _title(page),
        author=_first(named, "citation_author", "author", "article:author", "dc.creator")
        or _names(linked.get("author")),
        publisher=_first(named, "og:site_name", "citation_publisher", "dc.publisher")
        or _names(linked.get("publisher")),
        published_at=_date(
            _first(
                named,
                "article:published_time",
                "citation_publication_date",
                "citation_online_date",
                "datepublished",
                "dcterms.issued",
                "dc.date.issued",
                "dc.date",
                "publish-date",
                "pubdate",
            ),
            linked.get("datePublished"),
            *_marked_dates(page),
        )
        or date_in_path(urlsplit(url).path),
        updated_at=_date(
            _first(named, "article:modified_time", "og:updated_time", "dcterms.modified"),
            linked.get("dateModified"),
        ),
    )


def _meta(page: HtmlElement) -> dict[str, str]:
    """The first value of each name. Several authors are joined."""
    values: dict[str, str] = {}
    for element in page.iter("meta"):
        name = element.get("property") or element.get("name") or element.get("itemprop") or ""
        content = tidy(element.get("content") or "")
        name = name.strip().lower()
        if not name or not content:
            continue
        if name == "citation_author" and name in values:
            values[name] += f"; {content}"
        else:
            values.setdefault(name, content)
    return values


def _first(values: dict[str, str], *names: str) -> str:
    """Leaves out addresses: some sites give the author's profile and no name."""
    stated = (values.get(name, "") for name in names)
    return next((value for value in stated if value and "://" not in value), "")


def _title(page: HtmlElement) -> str:
    for path in (".//head/title", ".//title", ".//h1"):
        element = page.find(path)
        if element is not None and (text := tidy(element.text_content())):
            return text
    return ""


def _linked_data(page: HtmlElement) -> dict[str, Any]:
    """The JSON-LD object that describes the page's main content."""
    for script in page.iterfind(".//script[@type='application/ld+json']"):
        try:
            data = json.loads(script.text or "")
        except ValueError, RecursionError:
            continue
        for item in _objects(data):
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(name).endswith(_ARTICLE_TYPES) for name in kinds) and (
                "datePublished" in item or "author" in item
            ):
                return item
    return {}


def _objects(data: Any) -> Iterator[dict[str, Any]]:
    for item in data if isinstance(data, list) else [data]:
        if isinstance(item, dict):
            yield item
            if isinstance(item.get("@graph"), list):
                yield from _objects(item["@graph"])


def _names(value: Any) -> str:
    items = value if isinstance(value, list) else [value]
    names = [item.get("name") if isinstance(item, dict) else item for item in items]
    return "; ".join(tidy(name) for name in names if isinstance(name, str))[:500]


def _marked_dates(page: HtmlElement) -> Iterator[str]:
    """`<time>` elements that are said to be the date of publication, not just any date."""
    for element in page.iter("time"):
        before = element.getprevious()
        lead = (before.tail if before is not None else _text_of_parent(element)) or ""
        words = f"{lead[-40:]} {element.get('class') or ''} {element.get('itemprop') or ''}".lower()
        if element.get("pubdate") is not None or any(word in words for word in _PUBLISHED_WORDS):
            yield element.get("datetime") or element.text_content()


def _text_of_parent(element: HtmlElement) -> str | None:
    parent = element.getparent()
    return parent.text if parent is not None else None


def _date(*written: Any) -> datetime | None:
    for value in written:
        if isinstance(value, str) and (moment := read_date(value)):
            return moment
    return None
