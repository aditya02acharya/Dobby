"""A text as a small tree that every writer (Word, HTML, slides) turns into its own format."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dobby.deliverables.charts import Chart


@dataclass(frozen=True)
class Span:
    """Words with one look. A citation is a span of its own, with no words."""

    text: str = ""
    bold: bool = False
    italic: bool = False
    code: bool = False
    strike: bool = False
    url: str = ""
    claim: int | None = None
    line_break: bool = False


type Spans = list[Span]


@dataclass(frozen=True)
class Heading:
    level: int
    spans: Spans


@dataclass(frozen=True)
class Paragraph:
    spans: Spans


@dataclass(frozen=True)
class ListBlock:
    ordered: bool
    start: int
    items: list[list[Block]]


@dataclass(frozen=True)
class Quote:
    blocks: list[Block]


@dataclass(frozen=True)
class Code:
    text: str
    language: str = ""


@dataclass(frozen=True)
class Table:
    rows: list[list[Spans]]  # the first is the heading
    align: list[str]  # "left" | "center" | "right" for each column
    source: Spans


@dataclass(frozen=True)
class ChartBlock:
    chart: Chart
    source: Spans


@dataclass(frozen=True)
class Picture:
    name: str  # as written in the Markdown, such as "map.png"
    description: str
    caption: Spans  # the description with its citations


@dataclass(frozen=True)
class Rule:
    pass


type Block = Heading | Paragraph | ListBlock | Quote | Code | Table | ChartBlock | Picture | Rule


def words(spans: Sequence[Span]) -> str:
    return "".join("\n" if span.line_break else span.text for span in spans)


def walk(blocks: Sequence[Block]) -> Iterator[Block]:
    """Every block, also those inside lists and quotes."""
    for block in blocks:
        yield block
        match block:
            case Quote(blocks=inner):
                yield from walk(inner)
            case ListBlock(items=items):
                for item in items:
                    yield from walk(item)


def citations(blocks: Sequence[Block]) -> Iterator[int]:
    """The claims that the blocks refer to, in the order a reader meets them."""
    for block in walk(blocks):
        for spans in _words_in(block):
            yield from claims_in(spans)


def _words_in(block: Block) -> Iterator[Spans]:
    match block:
        case Heading() | Paragraph():
            yield block.spans
        case Table():
            for row in block.rows:
                yield from row
            yield block.source
        case ChartBlock():
            yield block.source
        case Picture():
            yield block.caption


def claims_in(spans: Spans) -> list[int]:
    return [span.claim for span in spans if span.claim is not None]
