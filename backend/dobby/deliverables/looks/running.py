"""Which words of a header or footer belong to whoever sends the letter, and which to the one
document they stood in.

"Nordwind GmbH, Hafenstr. 3, 20457 Hamburg" is a letterhead. "Vertrag Nr. 77/2026 – Lieferant: …"
is not, and on the next document it would be false. A part stays only when it is known to be the
first kind, because words that are missing are quickly added and wrong ones are sent out. Pictures,
lines and page numbers are never touched.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from .names import full, local

_PARTS = re.compile(r"[\t\n|·•]+|\s+[-–—]\s+|;\s+|,\s+(?!(?:Inc|Ltd|LLC|S\.?A|S\.?L)\b)")
_PAGE = re.compile(
    r"(?:\W|\b(?:page|seite|p\.|s\.|pagina|página|of|von|de|sur|van|di)(?!\w))+", re.IGNORECASE
)
_OF_ONE_DOCUMENT = re.compile(
    r"\b(?:contract|agreement|vertrag|contrat|contrato|contratto|overeenkomst|offer|angebot|offre"
    r"|oferta|offerte|invoice|rechnung|facture|factura|report|bericht|rapport|informe|project"
    r"|projekt|projet|proyecto|draft|entwurf|version|rev(?:ision)?|stand(?!ard)|date|datum|supplier"
    r"|lieferant|fournisseur|proveedor|leverancier|customer|client|kunde|cliente|klant|buyer"
    r"|seller|käufer|verkäufer|auftraggeber|auftragnehmer|landlord|tenant|mieter|vermieter"
    r"|between|zwischen|entre|tussen)\w{0,3}\b",
    re.IGNORECASE,
)
_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.\w|\bwww\.|https?://"
    # With the number itself: "Mobile strategy 2027" and "The new VAT rules" are titles.
    r"|\b(?:tel|telefon|telephone|phone|fax|fon|mobil|mobile)\b[.:\s]{0,3}[+(]?\d(?:[\s()/.–-]{0,3}\d){5}"
    r"|\b(?:iban|bic|swift|hrb|hra|kvk|siret|siren|vat|ust|mwst|steuer(?:nummer|nr)|cif|nif|tva)\b"
    r"(?=[^\d]{0,16}\d)[-.:\s]{0,3}(?:(?:id|reg|nr|no|number|idnr|intra\w*)\b[-.:\s]{0,3}){0,3}"
    r"(?:[A-Z]{0,8}\d|\w\d{6})"
    r"|\b(?:amtsgericht|handelsregister|geschäftsführer(?:in)?|register\s+of\s+companies"
    r"|registered\s+(?:in|office)|company\s+(?:no|number)|bank\s*:)",
    re.IGNORECASE,
)
_COMPANY = re.compile(
    r"(?:^|\s|,)(?:GmbH|mbH|AG|KG|OHG|UG|e\.\s?V\.|eG|GbR|Ltd|Limited|LLP|LLC|PLC|plc|Inc|Corp"
    r"|S\.?A\.?|S\.?A\.?S|S\.?A\.?R\.?L|S\.?L\.?|S\.?p\.?A|S\.?r\.?l|B\.?V|N\.?V|A/S|AB|Oy|ApS)"
    r"\.?(?=$|\s|,)"
)
# "Acquisition of Nordwind GmbH" is a title: in a name each word is written large.
_JOINS_NAMES = re.compile(r"(?:&|\+|und|and|et|y|e|\W+)")
_STREET = re.compile(
    # The whole part, because "House at 12 Harbour Street" is what one contract is about.
    r"(?:[\w-]+|(?:[\w.-]+\s+){1,2})(?:stra(?:ß|ss)e|str\.|platz|allee|gasse|weg|damm|ufer)\s*\d+\s?\w?"
    r"|\d+\w?\s+(?:[\w'-]+\s+){1,3}(?:street|st\.?|road|rd\.?|avenue|ave\.?|lane|way|square|quay)"
    r"|(?:\d+\w?,?\s+)(?:rue|avenue|boulevard)\s+[\w\s'’-]+"
    r"|(?:rue|calle|avenida|via|piazza|plaza)\s+[\w\s'’-]+\d+\w?",
    re.IGNORECASE,
)
_TOWN = re.compile(
    r"(?:[A-Z]{1,2}-)?(?!(?:19|20)\d\d\s)\d{4,5}\s+[A-ZÄÖÜ][\w-]+(?:\s[A-ZÄÖÜ(][\w)-]+)*$"
    r"|(?:[A-Z][\w-]+\s)*(?:[A-Z]{1,2}\d\w?\s\d[A-Z]{2}|[A-Z]{2}\s\d{5})$"
)
_DOMAIN = re.compile(r"(?:@|www\.|https?://(?:www\.)?)([\w-]{3,})\.", re.IGNORECASE)
_LETTERS = re.compile(r"\W+")
_LONGEST = 1_000  # characters of a paragraph; no letterhead is as long


@dataclass(frozen=True)
class _Part:
    """Between two tabs, commas or dashes, with the mark that stands before it."""

    start: int
    end: int
    words: str


def keep_letterhead(root: Any, company: str) -> None:
    """`company` is what the properties of the file name as such, if anything."""
    paragraphs = [(nodes, _text(nodes)) for nodes in _paragraphs(root)]
    names = {_letters(each) for each in _DOMAIN.findall(_short(paragraphs))}
    names |= {_letters(company)} - {""}
    parts = [_parts(text) if len(text) <= _LONGEST else [] for _, text in paragraphs]
    is_letterhead = any(_sender(each.words, names) for listed in parts for each in listed)
    parties = _parties([each.words for listed in parts for each in listed], names)
    for (nodes, text), listed in zip(paragraphs, parts, strict=True):
        stay = _staying(listed, names, parties, is_letterhead=is_letterhead)
        if len(stay) < len(listed) or not listed:
            _leave(nodes, text, stay)
    for node in root.iter():  # letters across the page, such as "DRAFT"
        if local(node) == "textpath" and not _sender(node.get("string", ""), names):
            node.set("string", "")


def _parties(parts: Sequence[str], names: set[str]) -> set[str]:
    """Of several companies side by side one may be the other party of a contract. Only the one that
    an address or the file itself names is known to be the sender."""
    companies = {
        _letters(words) for words in parts if _COMPANY.search(words) and _sender(words, names)
    }
    unnamed = {each for each in companies if not any(name in each for name in names)}
    return unnamed if len(companies) > 1 else set()


def _staying(
    parts: Sequence[_Part], names: set[str], parties: set[str], *, is_letterhead: bool
) -> list[_Part]:
    strange = [_letters(each.words) in parties for each in parts]
    stays = [
        not other and _stays(each.words, names, is_letterhead=is_letterhead)
        for each, other in zip(parts, strange, strict=True)
    ]
    # "Austin" in "Acme, 12 Main Street, Austin, TX 78701": half an address is worse than none.
    within = [
        0 < at < len(parts) - 1
        and stays[at - 1] and stays[at + 1]
        and bool(parts[at - 1].words and parts[at + 1].words)
        and not strange[at]
        and not re.search(r"[\d:]", each.words)
        and not _OF_ONE_DOCUMENT.search(each.words)
        for at, each in enumerate(parts)
    ]  # fmt: skip
    stays = [a or b for a, b in zip(stays, within, strict=True)]
    # The town of a street that went, such as that of a house to let.
    for at in range(1, len(parts)):
        if _TOWN.match(parts[at].words) and parts[at - 1].words and not stays[at - 1]:
            stays[at] = False
    return [each for each, stay in zip(parts, stays, strict=True) if stay]


def _stays(words: str, names: set[str], *, is_letterhead: bool) -> bool:
    if not words or _PAGE.fullmatch(words) or _sender(words, names):
        return True
    return is_letterhead and bool(_TOWN.match(words)) and not _OF_ONE_DOCUMENT.search(words)


def _sender(words: str, names: set[str]) -> bool:
    """Whether it says who sends the letter, or how to reach them."""
    if not words.strip() or _OF_ONE_DOCUMENT.search(words):
        return False
    if _letters(words) in names or _CONTACT.search(words) or _STREET.fullmatch(words):
        return True
    is_name = all(
        each[0].isupper() or _JOINS_NAMES.fullmatch(each) or _COMPANY.fullmatch(each)
        for each in words.split()
    )
    return is_name and len(_COMPANY.findall(words)) == 1 and not re.search(r"[\d:]", words)


def _short(paragraphs: Sequence[tuple[Sequence[Any], str]]) -> str:
    return "\n".join(text for _, text in paragraphs if len(text) <= _LONGEST)


def _letters(words: str) -> str:
    return _LETTERS.sub("", words).casefold()


# --- the words of a paragraph ---------------------------------------------------------------------


def _paragraphs(root: Any) -> Iterator[list[Any]]:
    """The elements with the words of each paragraph. What a field shows, such as the number of the
    page, is none of them, and a text box in it has paragraphs of its own."""
    for paragraph in root.iter(full("w:p")):
        nodes, depth = [], 0
        for node in paragraph.iter(*map(full, ("w:t", "w:tab", "w:br", "w:fldChar"))):
            if next(node.iterancestors(full("w:p"))) is not paragraph:
                continue
            if local(node) == "fldChar":
                kind = node.get(full("w:fldCharType"))
                depth += (kind == "begin") - (kind == "end")
            elif not (depth or _within(node, "w:fldSimple") or _within(node, "w:tabs")):
                nodes.append(node)
        if nodes:
            yield nodes


def _within(node: Any, name: str) -> bool:
    return next(node.iterancestors(full(name)), None) is not None


def _said(node: Any) -> str:
    return (node.text or "") if local(node) == "t" else "\t"


def _text(nodes: Sequence[Any]) -> str:
    return "".join(map(_said, nodes))


def _parts(text: str) -> list[_Part]:
    found, at = [], 0
    for mark in _PARTS.finditer(text):
        found.append((at, mark.start()))
        at = mark.end()
    found.append((at, len(text)))
    return [_Part(start, end, text[start:end].strip()) for start, end in found]


def _leave(nodes: Sequence[Any], text: str, stay: Sequence[_Part]) -> None:
    """Only these parts, with the mark between two that stood side by side. Tabs hold the places of
    a header, so they stay."""
    kept = [False] * len(text)
    for each in stay:
        kept[each.start : each.end] = [True] * (each.end - each.start)
    ends = {each.end: each for each in stay if each.words}
    starts = {each.start for each in stay if each.words}
    for mark in _PARTS.finditer(text) if stay else ():
        if mark.start() in ends and mark.end() in starts:
            kept[mark.start() : mark.end()] = [True] * len(mark[0])
    at = 0
    for node in nodes:
        size = len(_said(node))
        if local(node) == "t":
            node.text = "".join(c for c, stays in zip(text[at:], kept[at : at + size]) if stays)  # noqa: B905
        at += size
