"""Which words of a header or footer belong to whoever sends the letter, and which to the one
document they stood in.

"Nordwind GmbH, Hafenstr. 3, 20457 Hamburg" is a letterhead. "Vertrag Nr. 77/2026 – Lieferant: …"
is not, and on the next document it would be false. A part stays only when it is known to be the
first kind, because words that are missing are quickly added and wrong ones are sent out. Pictures,
lines and page numbers are never touched.

Another party of that document is known by not being the sender: the file names its own company, or
an address belongs to a company beside it.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from dobby.deliverables.exports.packages import Package, read_xml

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
    r"(?:^|\s|,)(?:GmbH\s*&\s*Co\.?\s*(?:KGaA|KG|OHG)|GmbH|mbH|AG|KG|OHG|UG|e\.\s?V\.|eG|GbR|Ltd|Limited|LLP|LLC|PLC|plc|Inc|Corp"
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
_HOST = re.compile(r"(?:([\w.+-]+)@|www\.|https?://(?:www\.)?)([\w-]+(?:\.[\w-]+)+)", re.IGNORECASE)
# There the name in front of the @ says whose address it is.
_FOR_ANYBODY = frozenset(
    {"gmail", "googlemail", "gmx", "web", "tonline", "freenet", "outlook", "hotmail", "live"}
    | {"yahoo", "icloud", "aol", "proton", "protonmail", "posteo", "orange", "wanadoo", "libero"}
)
# The box of a firm. "anna@nordwind.example" may as well be whom the letter went to.
_OF_A_FIRM = re.compile(
    r"www\.|https?://|\b(?:info|kontakt|contact|office|mail|post|hello|hallo|service|sales|support"
    r"|buero|zentrale|verwaltung)@",
    re.IGNORECASE,
)
_UNDER_A_COUNTRY = frozenset({"co", "com", "org", "net", "ac", "gov"})  # as in "acme.co.uk"
# "Lieferant: Nordwind GmbH, Hafenstr. 3": what follows is about them as well.
_ANOTHER_PARTY = re.compile(
    r"\b(?:with|mit|avec|(?:supplier|lieferant|fournisseur|proveedor|leverancier|customer|client|kunde|cliente|klant"
    r"|buyer|seller|käufer|verkäufer|auftraggeber|auftragnehmer|landlord|tenant|mieter|vermieter"
    r"|between|zwischen|entre|tussen)\w{0,3})\b",
    re.IGNORECASE,
)
# "Offer to Nordwind GmbH", "z. Hd. anna@nordwind.example".
_TO_SOMEBODY = re.compile(
    r"\b(?:to|for|attn|attention|für|an|hd|pour|para|per|voor)\b", re.IGNORECASE
)
_LABEL = re.compile(
    rf"{_ANOTHER_PARTY.pattern}\s*:|\b(?:prepared|created|submitted|erstellt)\s+(?:for|für|to)\b",
    re.IGNORECASE,
)
# In front of a company: "Due Diligence Nordwind GmbH".
_TITLE = re.compile(
    r"\b(?:due\s+diligence|audit|review|proposal|analysis|analyse|strategy|strategie|acquisition"
    r"|merger|presentation|präsentation|memo|minutes|agenda|protokoll|konzept|gutachten|\w*prüfung"
    r"|\w*abschluss|bilanz|budget|\w*plan|study|studie|übernahme|quotation|tender|ausschreibung"
    r"|workshop|kick-?off|meeting|status|summary|overview|übersicht)\b",
    re.IGNORECASE,
)
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})  # as addresses write them
_LETTERS = re.compile(r"\W+")
_LONGEST = 1_000  # characters of a paragraph; no letterhead is as long


@dataclass(frozen=True)
class _Part:
    """Between two tabs, commas or dashes, with the mark that stands before it."""

    start: int
    end: int
    words: str


@dataclass(frozen=True)
class _Known:
    """Who the sender is, and who is not. All in small letters without anything between them."""

    names: frozenset[str]
    hosts: frozenset[str]  # of the sender's addresses: "acme" of info@acme.example
    others: frozenset[str]  # companies

    def is_strange(self, words: str) -> bool:
        return _letters(words) in self.others or not self.hosts.issuperset(_hosts(words))


@dataclass(frozen=True)
class _Paragraph:
    nodes: Sequence[Any]  # the elements with its words
    text: str
    parts: Sequence[_Part]

    @classmethod
    def of(cls, nodes: Sequence[Any]) -> _Paragraph:
        text = _text(nodes)
        return cls(nodes, text, _parts(text) if len(text) <= _LONGEST else [])

    def leave(self, stay: Sequence[_Part]) -> None:
        if len(stay) < len(self.parts) or not self.parts:
            _leave(self.nodes, self.text, stay)


def company_of(files: Package) -> str:
    """As Office keeps it from whoever the program is registered to."""
    properties = files.get("docProps/app.xml")
    root = read_xml(properties) if properties else ()
    return next((node.text or "" for node in root if local(node) == "Company"), "")


def keep_letterhead(roots: Sequence[Any], company: str) -> None:
    """In all headers and footers of one file, because one may say who the other is from.
    `company` is what the properties of the file name as such, if anything."""
    running = [[_Paragraph.of(nodes) for nodes in _paragraphs(root)] for root in roots]
    known = _known([each.words for page in running for one in page for each in one.parts], company)
    for root, page in zip(roots, running, strict=True):
        is_letterhead = any(_sender(each.words, known) for one in page for each in one.parts)
        for one in page:
            one.leave(_staying(one.parts, known, is_letterhead=is_letterhead))
        for node in root.iter():  # letters across the page, such as "DRAFT"
            if local(node) == "textpath" and not _sender(node.get("string", ""), known):
                node.set("string", "")


def leave_out_others(roots: Sequence[Any], company: str) -> None:
    """What stands on the masters and layouts of a deck is on every slide by intention, such as a
    slogan, so only what says or reaches another party goes."""
    written = [_Paragraph.of(nodes) for root in roots for nodes in _on_slides(root)]
    known = _known([each.words for one in written for each in one.parts], company)
    for one in written:
        gone = [
            known.is_strange(each.words)
            or _LABEL.search(each.words) is not None
            or (_COMPANY.search(each.words) is not None and _is_to_another(each.words))
            or len(_COMPANY.findall(each.words)) > 1
            for each in one.parts
        ]
        one.leave([each for each, goes in zip(one.parts, gone, strict=True) if not goes])


def _known(parts: Sequence[str], company: str) -> _Known:
    """What nothing ties to the sender is left out: missing words are quickly added."""
    of_party = [_letters(each) for each in parts if _is_to_another(each)]

    def is_party(name: str) -> bool:
        return any(name in each for each in of_party)

    companies = {words for words in parts if _COMPANY.search(words) and _is_name(words)}
    others = {each for each in companies if is_party(_letters(each))}
    companies -= others
    hosts = {each for words in parts for each in _hosts(words) if not is_party(each)}
    if _COMPANY.search(company):
        own = {each for each in hosts if _belongs(each, company)}
        others |= {each for each in companies if not _belongs(_core(each), company)}
    else:  # often empty, or "Home"
        own = {each for each in hosts if any(_belongs(each, one) for one in (*companies, company))}
        if not companies:
            own = own or hosts
        if len(own) > 1:  # each party has its own
            own = {each for each in own if _belongs(each, company)}
        if len(companies) > 1 and not any(
            own & _hosts(each) and _OF_A_FIRM.search(each) for each in parts
        ):
            own = {each for each in own if _belongs(each, company)}
        if len(companies) > 1:
            named = [*own, _letters(company)]
            others |= {c for c in companies if not any(n and n in _letters(c) for n in named)}
    names = own | {_letters(company), _core(company)} - {""}
    return _Known(frozenset(names), frozenset(own), frozenset(map(_letters, others)))


def _is_to_another(words: str) -> bool:
    """ "Acme Client Services GmbH" is the name of a firm, and "Client Nordwind GmbH" says who one
    is to the sender."""
    if _COMPANY.search(words) and _is_name(words):
        return _ANOTHER_PARTY.match(words) is not None
    return bool(_ANOTHER_PARTY.search(words) or _TO_SOMEBODY.search(words))


def _belongs(name: str, company: str) -> bool:
    """ "acme" to "Acme Freight Ltd", and "acme-group" to "Acme Ltd"."""
    core = _core(company)
    if not core or not name:
        return False
    initials = "".join(word[0] for word in _COMPANY.sub(" ", company).split() if word[0].isalnum())
    return name in core or core in name or name == initials.casefold()


def _core(company: str) -> str:
    return _letters(_COMPANY.sub(" ", company))


def _hosts(words: str) -> set[str]:
    """Whose address it is: "acme" in "info@mail.acme.co.uk" and "acme@gmail.com"."""
    found = set()
    for box, host in _HOST.findall(words):
        labels = host.casefold().split(".")[:-1]
        while len(labels) > 1 and labels[-1] in _UNDER_A_COUNTRY:
            labels.pop()
        owner = _letters(labels[-1])
        found.add(_letters(box) if box and owner in _FOR_ANYBODY else owner)
    return found


def _staying(parts: Sequence[_Part], known: _Known, *, is_letterhead: bool) -> list[_Part]:
    strange = [known.is_strange(each.words) for each in parts]
    stays = [
        not other and _stays(each.words, known, is_letterhead=is_letterhead)
        for each, other in zip(parts, strange, strict=True)
    ]
    # "Austin" in "Acme, 12 Main Street, Austin, TX 78701": half an address is worse than none.
    within = [
        0 < at < len(parts) - 1
        and stays[at - 1] and stays[at + 1]
        and _is_place(parts[at - 1].words)
        and bool(parts[at + 1].words)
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
    is_theirs = False  # the address and the number behind the name of another party
    for at, each in enumerate(parts):
        if _letters(each.words) in known.others or (
            _ANOTHER_PARTY.search(each.words) and _is_to_another(each.words)
        ):
            is_theirs = True
        elif _names_sender(each.words, known):
            is_theirs = False
        elif is_theirs and each.words and not _PAGE.fullmatch(each.words):
            stays[at] = False
    return [each for each, stay in zip(parts, stays, strict=True) if stay]


def _is_place(words: str) -> bool:
    return bool(_STREET.fullmatch(words) or _TOWN.match(words))


def _names_sender(words: str, known: _Known) -> bool:
    return (
        _letters(words) in known.names
        or bool(_hosts(words) & known.hosts)
        or (bool(_COMPANY.search(words)) and _is_name(words))
    )


def _stays(words: str, known: _Known, *, is_letterhead: bool) -> bool:
    if not words or _PAGE.fullmatch(words) or _sender(words, known):
        return True
    return is_letterhead and bool(_TOWN.match(words)) and not _OF_ONE_DOCUMENT.search(words)


def _sender(words: str, known: _Known) -> bool:
    """Whether it says who sends the letter, or how to reach them."""
    if not words.strip() or known.is_strange(words):
        return False
    if _is_name(words) and any(_core(words).startswith(each) for each in known.hosts):
        return True  # also "Acme Project Services GmbH"
    if _OF_ONE_DOCUMENT.search(words):
        return False
    if _letters(words) in known.names or _CONTACT.search(words) or _STREET.fullmatch(words):
        return True
    starts_with_sender = any(_letters(words).startswith(each) for each in known.names)
    return _is_name(words) and (starts_with_sender or not _TITLE.search(words))


def _is_name(words: str) -> bool:
    """Of one company."""
    is_name = all(
        each[0].isupper() or _JOINS_NAMES.fullmatch(each) or _COMPANY.fullmatch(each)
        for each in words.split()
    )
    return is_name and len(_COMPANY.findall(words)) == 1 and not re.search(r"[\d:]", words)


def _letters(words: str) -> str:
    return _LETTERS.sub("", words).lower().translate(_UMLAUTS)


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


def _on_slides(root: Any) -> Iterator[list[Any]]:
    """The same of a master or layout, without the places for what a slide says."""
    for shape in root.iter(full("p:sp")):
        if shape.find(f".//{full('p:ph')}") is not None:
            continue
        for paragraph in shape.iter(full("a:p")):
            if nodes := [
                node
                for node in paragraph.iter(full("a:t"), full("a:br"))
                if not _within(node, "a:fld")
            ]:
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
