"""The main content of a web page, without menus, advertising and hidden text."""

import re
from urllib.parse import urljoin

import trafilatura
from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from lxml.html import HtmlElement, HTMLParser, document_fromstring
from trafilatura.settings import Document

from dobby.contract import Receipt

from .dates import stated_date, write_date
from .document import Extracted, Link, lacking
from .kinds import Given
from .page_facts import read_facts
from .plain import decode, read_text
from .words import count
from .writer import TextFull, Writer, row, tidy

_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([a-zA-Z0-9_-]+)", re.IGNORECASE)
_HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.IGNORECASE)
_NESTED = frozenset({"list", "item"})
_BLOCKS = frozenset({"lb", "p", "list", "item", "table", "row", "cell", "head", "quote"})
_MOST_LINKS = 80
_THIN = 250  # characters: less than this is hardly the content of a page


def read_html(given: Given) -> Extracted:
    page = _parse(given)
    if page is None:
        return Extracted.unreadable("This page is empty.")
    facts = read_facts(page, given.url)
    links = _links(page, _base(page, given.url))
    has_scripts = page.find(".//script") is not None
    _prepare(page)
    writer, is_whole = _main_content(page, given.until)
    if has_scripts and given.path and writer.length < _THIN:
        return read_text(given)  # a program that somebody hands over, to be read as one
    if not writer.text:
        reason = " without running its scripts" if has_scripts else ""
        return Extracted.unreadable(f"This page shows no text{reason}.")
    note = "" if is_whole else "The page is very long, and its end was not read."
    if has_scripts and writer.length < _THIN:
        note = "This page shows little text without running its scripts, so some may be missing."
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=facts.title,
        author=facts.author,
        publisher=facts.publisher,
        published_at=facts.published_at or stated_date(writer.text),
        updated_at=facts.updated_at,
        version=f"Updated {write_date(facts.updated_at)}" if facts.updated_at else "",
        links=_most_useful(links, writer.text),
        receipt=Receipt(
            what=f"Web page, {count(len(writer.text.split()), 'word')}", missing=lacking(note)
        ),
    )


def _parse(given: Given) -> HtmlElement | None:
    charset = _CHARSET.search(given.data[:4096])
    if charset and not given.charset:
        given = Given(given.data, charset=charset[1].decode("ascii"))
    text = decode(given)
    try:
        # As bytes, because lxml refuses text with an encoding declaration.
        return document_fromstring(
            text.encode("utf-8", "replace"), parser=HTMLParser(encoding="utf-8")
        )
    except etree.ParserError:
        return None


def _prepare(page: HtmlElement) -> None:
    """Remove what readers do not see, and keep what trafilatura would lose."""
    hidden = [
        element
        for element in page.iter(etree.Element)
        if element.get("hidden") is not None or _HIDDEN.search(element.get("style") or "")
    ]
    for element in hidden:
        if element.getparent() is not None and element.tag not in {"html", "body"}:
            element.drop_tree()
    for element in page.iter("time"):  # it drops these, and "Published ." is all that remains
        element.tag = "span"


def _main_content(page: HtmlElement, until: float) -> tuple[Writer, bool]:
    """Returns also whether this is all of it."""
    found = trafilatura.bare_extraction(page, favor_recall=True, include_comments=True)
    writer = Writer(until)
    try:
        if isinstance(found, Document):
            _write_all(writer, found.body)
            if found.commentsbody is not None and len(found.commentsbody):
                writer.heading("Comments", 2)
                _write_all(writer, found.commentsbody)
        if writer.length < _THIN:
            everything = trafilatura.html2txt(page)
            if len(everything) > 2 * writer.length:
                writer = Writer(until)
                writer.paragraph(everything)
    except TextFull:
        return writer, False
    return writer, True


def _write_all(writer: Writer, body: etree._Element | None) -> None:
    for element in body if body is not None else ():
        _write(writer, element)


def _write(writer: Writer, element: etree._Element) -> None:
    match element.tag:
        case "head":
            level = (element.get("rend") or "h2").lstrip("h")
            writer.heading(_text(element), int(level) if level.isdecimal() else 2)
        case "list":
            _write_list(writer, element)
            writer.line("")
        case "table":
            for line in element.iter("row"):
                writer.line(row([_text(cell) for cell in line.iter("cell")]))
            writer.line("")
        case "code":
            writer.paragraph("".join(element.itertext()).strip("\n"))
        case "quote" if len(element):
            if element.text and element.text.strip():
                writer.paragraph(tidy(element.text))
            _write_all(writer, element)
        case _:
            writer.paragraph(_text(element))


def _write_list(writer: Writer, items: etree._Element, depth: int = 0) -> None:
    for item in items:
        if item.tag == "list":
            _write_list(writer, item, depth + 1)
            continue
        if text := _text(item, without=_NESTED):
            writer.line(f"{'  ' * depth}- {text}")
        for inner in item:
            if inner.tag == "list":
                _write_list(writer, inner, depth + 1)
            elif inner.tag == "item":
                _write_list(writer, item, depth + 1)
                break


def _text(element: etree._Element, *, without: frozenset[str] = frozenset()) -> str:
    """All words inside, with a space wherever the page starts a new line or block."""
    words: list[str] = [element.text or ""]
    for inner in element:
        if inner.tag in without:
            words.append(" ")
        else:
            gap = " " if inner.tag in _BLOCKS else ""
            words += [gap, _text_untidied(inner), gap]
        words.append(inner.tail or "")
    return tidy("".join(words))


def _text_untidied(element: etree._Element) -> str:
    words = [element.text or ""] if isinstance(element.tag, str) else []
    for inner in element:
        gap = " " if inner.tag in _BLOCKS else ""
        words += [gap, _text_untidied(inner), gap, inner.tail or ""]
    return "".join(words)


def _base(page: HtmlElement, url: str) -> str:
    """What the page's links are relative to."""
    base = page.find(".//base[@href]")
    try:
        return url if base is None else urljoin(url, base.get("href", ""))
    except ValueError:
        return url


def _links(page: HtmlElement, base: str) -> list[Link]:
    found: dict[str, Link] = {}
    for element in page.iter("a"):
        try:
            url = urljoin(base, (element.get("href") or "").strip())
        except ValueError:
            continue
        text = tidy(element.text_content())[:200]
        if text and url.startswith(("http://", "https://")) and url.partition("#")[0] != base:
            found.setdefault(url, Link(text=text, url=url))
    return list(found.values())


def _most_useful(links: list[Link], text: str) -> list[Link]:
    """Those in the main content first, because menus come before it on most pages."""
    return sorted(links, key=lambda link: link.text not in text)[:_MOST_LINKS]
