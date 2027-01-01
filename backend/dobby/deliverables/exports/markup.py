"""Reads Markdown into the tree that the writers work from."""

import html
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.token import Token

from dobby.core.errors import Invalid
from dobby.deliverables.charts import parse_chart, parse_table
from dobby.evidence.marks import MARKER

from .tree import (
    Block,
    ChartBlock,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Picture,
    Quote,
    Rule,
    Span,
    Spans,
    Table,
    claims_in,
    walk,
    words,
)

# Markers are hidden from the parser, which would take `[^c12](…)` for a link. These brackets count
# as punctuation, so that `**bold.**[^c12]` still ends where the writer meant it to.
_HIDDEN = re.compile(r"⸨c(\d+)⸩")
_BEFORE_PERCENT = re.compile(r"(?<=\d) (?=%)")
_MARKUP = re.compile(r"<!--.*?-->|<(script|style)\b.*?</\1\s*>|<[^>]*>", re.IGNORECASE | re.DOTALL)
_SOURCE_SETTING = re.compile(r"\s*(?:source|note)\s*:", re.IGNORECASE)
_LOOKS = {"strong": "bold", "em": "italic", "s": "strike"}  # as the parser calls them, and `Span`
_BREAK_TAG = re.compile(r"<br\s*/?>", re.IGNORECASE)


_PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])


def parse(text: str) -> list[Block]:
    return _Reader(_PARSER.parse(_hidden(text))).blocks()


def _hidden(text: str) -> str:
    return MARKER.sub(r"⸨c\1⸩", text)


def pictures(text: str) -> list[str]:
    """Names of the picture files that the text shows."""
    shown = (block for block in walk(parse(text)) if isinstance(block, Picture))
    return list(dict.fromkeys(picture.name for picture in shown))


def data_lines(text: str) -> set[str]:
    """The lines inside chart and table blocks, which exports take apart."""
    return {
        line.strip()
        for token in _PARSER.parse(text)
        if token.type == "fence" and token.info.strip().lower() in ("chart", "table")
        for line in token.content.split("\n")
    }


def data_blocks(text: str) -> list[DataBlock]:
    """The chart and table blocks that can be read, as they are written."""
    found = []
    for token in _PARSER.parse(text):
        language = token.info.strip().lower()
        try:
            if token.type == "fence" and language == "chart":
                chart = parse_chart(token.content)
                found.append(DataBlock(chart.title, chart.rows, chart.source, chart.unit))
            elif token.type == "fence" and language == "table":
                rows, source = parse_table(token.content)
                found.append(DataBlock("", rows, source))
        except Invalid:
            continue  # refused when it was written
    return found


def problems(text: str) -> list[str]:
    """What cannot be shown as it is written, for whoever wrote it."""
    found = [
        f"The picture {child.attrs.get('src', '')} stands between words or in a table, where it "
        "cannot be shown. Put it on a line of its own."
        for token in _PARSER.parse(_hidden(text))
        if token.type == "inline" and not _is_picture(token)
        for child in token.children or []
        if child.type == "image"
    ]
    for token in _PARSER.parse(text):
        language = token.info.strip().lower()
        try:
            if token.type == "fence" and language == "chart":
                parse_chart(token.content)
            elif token.type == "fence" and language == "table":
                parse_table(token.content)
        except Invalid as problem:
            found.append(problem.message)
    return found


@dataclass(frozen=True)
class DataBlock:
    """What a chart or table block shows."""

    title: str
    rows: list[list[str]]  # the first is the heading
    source: str  # with its citation markers
    unit: str = ""


class _Reader:
    def __init__(self, tokens: Sequence[Token]) -> None:
        self._tokens = tokens
        self._position = 0

    def blocks(self, until: str = "") -> list[Block]:
        found: list[Block] = []
        while self._position < len(self._tokens):
            token = self._next()
            if token.type == until:
                break
            found += self._block(token)
        return found

    def _next(self) -> Token:
        token = self._tokens[self._position]
        self._position += 1
        return token

    def _block(self, token: Token) -> list[Block]:
        match token.type:
            case "heading_open":
                spans = _spans(self._next())
                self._next()
                return [Heading(int(token.tag[1]), spans)]
            case "paragraph_open":
                inline = self._next()
                self._next()
                return _paragraph(inline)
            case "bullet_list_open" | "ordered_list_open":
                return [self._list(token)]
            case "blockquote_open":
                return [Quote(self.blocks("blockquote_close"))]
            case "table_open":
                return [self._table()]
            case "fence" if fence_name(token) == "copy":
                return _to_send(token.content)
            case "fence" | "code_block":
                return [_fence(token)]
            case "hr":
                return [Rule()]
            case "html_block":
                spans = list(_with_citations(without_markup(token.content), Span()))
                return [Paragraph(spans)] if spans else []
        return []

    def _list(self, opening: Token) -> ListBlock:
        closing = opening.type.replace("open", "close")
        items = []
        while self._next_type() != closing:
            self._next()
            items.append(self.blocks("list_item_close"))
        self._next()
        return ListBlock(
            opening.type.startswith("ordered"), int(opening.attrs.get("start", 1)), items
        )

    def _next_type(self) -> str:
        return self._tokens[self._position].type

    def _table(self) -> Table:
        rows: list[list[Spans]] = []
        align: list[str] = []
        while (token := self._next()).type != "table_close":
            if token.type == "tr_open":
                rows.append([])
            elif token.type in ("th_open", "td_open"):
                rows[-1].append(_spans(self._next()))
                if token.type == "th_open":
                    style = str(token.attrs.get("style", ""))
                    align.append(style.rpartition(":")[2] or "")
        return Table(rows, [side or _side(rows, i) for i, side in enumerate(align)], [])


def _side(rows: list[list[Spans]], column: int) -> str:
    """Numbers line up on the right unless the writer said otherwise."""
    cells = [words(row[column]).strip() for row in rows[1:] if column < len(row)]
    filled = [cell for cell in cells if cell and cell not in {"-", "–", "n/a"}]
    numeric = [cell for cell in filled if re.fullmatch(r"[^\w]*[\d][\d.,\s]*\D{0,8}", cell)]
    return "right" if filled and len(numeric) == len(filled) else "left"


def fence_name(token: Token) -> str:
    return token.info.strip().split(" ")[0].lower()


def _fence(token: Token) -> Block:
    language = fence_name(token)
    text = _shown(token.content)
    try:
        if language == "chart":
            return _chart(token.content)
        if language == "table":
            rows, source = parse_table(text)
            cells = [[inline(cell) for cell in row] for row in rows]
            align = [_side(cells, column) for column in range(len(rows[0]))]
            return Table(cells, align, inline(source))
    except Invalid:
        pass  # refused when it was written; an older one is still readable as it stands
    return Code(text.rstrip("\n"), language)


def _to_send(text: str) -> list[Block]:
    """Words that somebody will send, which the web app offers to copy: exactly as they stand."""
    found: list[Block] = []
    for part in re.split(r"\n[ \t]*\n", text.strip("\n")):
        spans: Spans = []
        for line in part.strip("\n").split("\n"):
            spans += [Span(line_break=True)] if spans else []
            spans += _with_citations(line, Span())
        found.append(Paragraph(spans))
    return found


def _chart(content: str) -> ChartBlock:
    """Its source line is the only place for citations: inside a drawing they cannot be opened."""
    lines = content.split("\n")
    drawn = [line if _SOURCE_SETTING.match(line) else _HIDDEN.sub("", line) for line in lines]
    chart = parse_chart(_shown("\n".join(drawn)))
    source = inline(chart.source)
    cited = dict.fromkeys(int(marker[1]) for marker in _HIDDEN.finditer(content))
    moved = [Span(claim=number) for number in cited if number not in claims_in(source)]
    return ChartBlock(chart, [*source, *moved])


def _paragraph(token: Token) -> list[Block]:
    """A picture on its own line is a block. Between words only its description can stay."""
    if not _is_picture(token):
        return [Paragraph(_spans(token))]
    found: list[Block] = []
    caption: Spans = []
    for child in token.children or []:
        if child.type == "image":
            caption = _spans(child)
            name = unquote(str(child.attrs["src"]))
            found.append(Picture(name, words(caption), caption))
        else:  # citations after a picture belong to it
            caption += [span for span in _with_citations(child.content, Span()) if not span.text]
    return found


def _is_picture(token: Token) -> bool:
    children = token.children or []
    return any(child.type == "image" for child in children) and all(
        child.type == "image" or not _HIDDEN.sub("", child.content).strip(" .")
        for child in children
    )


def inline(text: str) -> Spans:
    """One line of Markdown."""
    [token] = _PARSER.parseInline(_hidden(text))
    return _spans(token)


def _spans(token: Token) -> Spans:
    look = Span()
    found: Spans = []
    for child in token.children or []:
        kind = child.type.removesuffix("_open").removesuffix("_close")
        if kind in _LOOKS:
            look = replace(look, **{_LOOKS[kind]: child.nesting > 0})
            continue
        match child.type:
            case "link_open":
                look = replace(look, url=safe_url(str(child.attrs.get("href", ""))))
            case "link_close":
                look = replace(look, url="")
            case "code_inline":
                found.append(replace(look, text=_shown(child.content), code=True))
            case "softbreak":
                found.append(replace(look, text=" "))
            case "hardbreak":
                found.append(replace(look, line_break=True))
            case "html_inline":
                if _BREAK_TAG.fullmatch(child.content):
                    found.append(replace(look, line_break=True))
                elif not child.content.startswith("<!--"):  # a citation may be in an attribute
                    found += [Span(claim=int(m[1])) for m in _HIDDEN.finditer(child.content)]
            case _:
                found += _with_citations(child.content, look)
    return found


def _with_citations(text: str, look: Span) -> Iterator[Span]:
    text = _BEFORE_PERCENT.sub("\u00a0", text)  # a figure and its sign stay on one line
    position = 0
    for marker in _HIDDEN.finditer(text):
        # The number follows the word directly, whatever space the writer left.
        if before := text[position : marker.start()].rstrip():
            yield replace(look, text=before)
        yield Span(claim=int(marker[1]))
        position = marker.end()
    if rest := text[position:]:
        yield replace(look, text=rest)


def _shown(text: str) -> str:
    return _HIDDEN.sub(r"[^c\1]", text)


def without_markup(source: str) -> str:
    """The words of HTML, on one line."""
    return " ".join(html.unescape(_MARKUP.sub(" ", source)).split())


def readable(text: str) -> str:
    """Without the control characters that no XML file can hold."""
    return "".join(c for c in text if c in "\n\t" or (c >= " " and c not in "\ufffe\uffff"))


def safe_url(url: str) -> str:
    """Only addresses a reader expects behind a link. `javascript:` is not one of them."""
    return url if re.match(r"(?:https?://|mailto:|#)", url, re.IGNORECASE) else ""
