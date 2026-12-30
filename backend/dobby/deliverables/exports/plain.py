"""Text without any markup, for places that can hold nothing else, such as speaker notes."""

from collections.abc import Sequence

from .notes import SourceNotes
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
    Spans,
    Table,
)


def plain_text(blocks: Sequence[Block], notes: SourceNotes) -> str:
    return "\n".join(_block(block, notes) for block in blocks)


def _block(block: Block, notes: SourceNotes) -> str:
    match block:
        case Heading() | Paragraph():
            return _spans(block.spans, notes)
        case ListBlock():
            return "\n".join(
                f"{f'{block.start + index}.' if block.ordered else '•'} {plain_text(item, notes)}"
                for index, item in enumerate(block.items)
            )
        case Quote():
            return plain_text(block.blocks, notes)
        case Code():
            return block.text
        case Table():
            rows = [" | ".join(_spans(cell, notes) for cell in row) for row in block.rows]
            return "\n".join([*rows, *_source(block.source, notes)])
        case ChartBlock():
            rows = [" | ".join(row) for row in block.chart.rows]
            return "\n".join([block.chart.title, *rows, *_source(block.source, notes)])
        case Picture():
            return _spans(block.caption, notes)
        case Rule():
            return ""


def _source(spans: Spans, notes: SourceNotes) -> list[str]:
    return [f"Source: {_spans(spans, notes).strip()}"] if spans else []


def _spans(spans: Spans, notes: SourceNotes) -> str:
    return "".join(
        f" [{notes.number(span.claim)}]"
        if span.claim is not None
        else ("\n" if span.line_break else span.text)
        for span in spans
    )
