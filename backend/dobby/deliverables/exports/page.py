"""Writes a single HTML file that needs nothing else: styles, pictures and charts are inside."""

import base64
from collections.abc import Sequence
from html import escape

from . import look
from .drawing import draw
from .manuscript import Manuscript
from .notes import Note
from .pictures import measure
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
    words,
)

NOTES_HEADING = "Notes and sources"
# Nothing in the file may run or load anything, whatever the text of a source contained.
_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
_STYLE = f"""
:root {{ color-scheme: light; --ink: #{look.INK}; --quiet: #{look.QUIET}; --rule: #{look.RULE};
  --faint: #{look.FAINT}; --accent: #{look.ACCENT}; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #fff; color: var(--ink);
  font: 1.0625rem/1.6 Cambria, Charter, "Noto Serif", Georgia, serif; }}
main {{ max-width: 44rem; margin: 0 auto; padding: 3rem 1.25rem 5rem; }}
h1, h2, h3, h4, table, figcaption, .label, .source, .chart {{
  font-family: Calibri, Carlito, "Segoe UI", system-ui, sans-serif; }}
h1.title {{ font: 400 2.1rem/1.15 Cambria, Charter, "Noto Serif", Georgia, serif;
  margin: 0 0 1.25rem; text-wrap: balance; }}
h1, h2, h3, h4 {{ line-height: 1.25; margin: 2.2em 0 .5em; text-wrap: balance; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.35rem; }} h3 {{ font-size: 1.1rem; }}
h4 {{ font-size: 1rem; }}
p, ul, ol {{ margin: 0 0 1em; }} li {{ margin: .25em 0; }} li > ul, li > ol {{ margin: .25em 0; }}
a {{ color: var(--accent); text-underline-offset: .15em; overflow-wrap: anywhere; }}
sup {{ line-height: 0; font-size: .72em; }} sup a {{ text-decoration: none; padding: 0 .1em; }}
blockquote {{ margin: 1.25em 0; padding-left: 1rem; border-left: 3px solid var(--accent);
  color: var(--quiet); }}
pre {{ background: var(--faint); padding: .8rem 1rem; overflow-x: auto; font-size: .85rem;
  line-height: 1.45; }}
hr {{ border: 0; border-top: 1px solid var(--rule); margin: 2rem 0; }}
figure {{ margin: 1.75rem 0; }} figure img {{ max-width: 100%; height: auto; display: block; }}
figcaption {{ font-weight: 700; margin-bottom: .4rem; }} figcaption span {{ font-weight: 400; }}
.source {{ color: var(--quiet); font-size: .875rem; margin-top: .4rem; }}
.wide {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: .95rem;
  font-variant-numeric: tabular-nums; }}
th, td {{ padding: .4rem .6rem; border-bottom: 1px solid var(--rule); vertical-align: top; }}
th {{ border-top: 1.5px solid var(--ink); border-bottom: 1.5px solid var(--ink); }}
tr:last-child td {{ border-bottom: 1.5px solid var(--ink); }}
.label {{ background: var(--faint); border-left: 4px solid var(--ink); padding: .7rem 1rem;
  margin-bottom: 2rem; font-size: .95rem; }} .label p {{ margin: 0; }}
.chart svg {{ width: 100%; height: auto; display: block; }}
details {{ font-size: .875rem; }} summary {{ color: var(--quiet); cursor: pointer; }}
.notes {{ font-size: .9rem; line-height: 1.5; padding-left: 1.6rem; }}
.notes li {{ margin: .5em 0; }} .notes li:target {{ background: var(--faint); }}
@page {{ margin: 2cm; }}
@media print {{ main {{ max-width: none; padding: 0; }} details {{ display: none; }}
  h1, h2, h3, h4, figcaption {{ break-after: avoid; }} figure, tr {{ break-inside: avoid; }} }}
"""


def write_page(manuscript: Manuscript) -> bytes:
    body = _Writer(manuscript).body()
    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{_POLICY}">
<title>{escape(manuscript.title)}</title>
<style>{_STYLE}</style>
</head>
<body><main>
{body}
</main></body>
</html>
"""
    return html.encode()


def notes_list(notes: Sequence[Note]) -> str:
    items = "\n".join(
        f'<li id="note-{note.number}">{_note(note)} '
        f'<a href="#ref-{note.number}" aria-label="Back to the text">↩</a></li>'
        for note in notes
    )
    return f'<ol class="notes">\n{items}\n</ol>'


def reference(number: int, *, first: bool) -> str:
    anchor = f' id="ref-{number}"' if first else ""
    return f'<sup><a{anchor} href="#note-{number}">{number}</a></sup>'


def _note(note: Note) -> str:
    parts = []
    for part in note.parts:
        text = f"<em>{escape(part.text)}</em>" if part.italic else escape(part.text)
        parts.append(f'<a href="{escape(part.url)}">{text}</a>' if part.url else text)
    return "".join(parts)


class _Writer:
    def __init__(self, manuscript: Manuscript) -> None:
        self._manuscript = manuscript
        self._referred: set[int] = set()

    def body(self) -> str:
        manuscript = self._manuscript
        parts = []
        if manuscript.label:
            lines = "".join(f"<p>{escape(line)}</p>" for line in manuscript.label.lines)
            parts.append(f'<div class="label" role="note">{lines}</div>')
        for index, block in enumerate(manuscript.blocks):
            if index == 0 and isinstance(block, Heading) and block.level == 1:
                parts.append(f'<h1 class="title">{self._spans(block.spans)}</h1>')
            else:
                parts.append(self._block(block))
        if notes := manuscript.notes.used:
            parts += [f"<h2>{NOTES_HEADING}</h2>", notes_list(notes)]
        return "\n".join(parts)

    def _block(self, block: Block) -> str:
        match block:
            case Heading():
                return f"<h{block.level}>{self._spans(block.spans)}</h{block.level}>"
            case Paragraph():
                return f"<p>{self._spans(block.spans)}</p>"
            case ListBlock():
                return self._list(block)
            case Quote():
                return f"<blockquote>{self._blocks(block.blocks)}</blockquote>"
            case Code():
                return f"<pre><code>{escape(block.text)}</code></pre>"
            case Table():
                table = self._table(block.rows, block.align)
                return (
                    f'<figure><div class="wide">{table}</div>{self._source(block.source)}</figure>'
                )
            case ChartBlock():
                return self._chart(block)
            case Picture():
                return self._picture(block)
            case Rule():
                return "<hr>"

    def _blocks(self, blocks: Sequence[Block]) -> str:
        return "\n".join(self._block(block) for block in blocks)

    def _spans(self, spans: Spans) -> str:
        parts = []
        for index, span in enumerate(spans):
            if span.claim is None:
                parts.append("<br>" if span.line_break else _words(span))
                continue
            number = self._manuscript.notes.number(span.claim)
            if index and spans[index - 1].claim is not None:
                parts.append("<sup>,</sup>")
            parts.append(reference(number, first=number not in self._referred))
            self._referred.add(number)
        return "".join(parts)

    def _list(self, block: ListBlock) -> str:
        tag = "ol" if block.ordered else "ul"
        start = f' start="{block.start}"' if block.ordered and block.start != 1 else ""
        items = []
        for item in block.items:
            first, rest = item[:1], item[1:]
            if first and isinstance(first[0], Paragraph):
                items.append(f"<li>{self._spans(first[0].spans)}{self._blocks(rest)}</li>")
            else:
                items.append(f"<li>{self._blocks(item)}</li>")
        return f"<{tag}{start}>{''.join(items)}</{tag}>"

    def _table(self, rows: list[list[Spans]], align: list[str]) -> str:
        written = []
        for index, row in enumerate(rows):
            tag = "td" if index else 'th scope="col"'
            cells = "".join(
                f'<{tag} style="text-align:{side}">{self._spans(cell)}</{tag[:2]}>'
                for cell, side in zip(row, align, strict=False)
            )
            written.append(f"<tr>{cells}</tr>")
        return f"<table><thead>{written[0]}</thead><tbody>{''.join(written[1:])}</tbody></table>"

    def _chart(self, block: ChartBlock) -> str:
        chart = block.chart
        unit = f" <span>{escape(chart.unit)}</span>" if chart.unit and chart.unit != "%" else ""
        rows = [[[Span(cell)] for cell in row] for row in chart.rows]
        data = self._table(rows, ["left", *["right"] * len(chart.series)])
        return (
            f'<figure class="chart"><figcaption>{escape(chart.title)}{unit}</figcaption>'
            f"{draw(chart)}{self._source(block.source)}"
            f"<details><summary>Show the data</summary>{data}</details></figure>"
        )

    def _picture(self, block: Picture) -> str:
        data = self._manuscript.pictures.get(block.name)
        picture = measure(data) if data else None
        description = escape(block.description)
        if picture is None:
            return f"<p>Picture: {self._spans(block.caption or [Span(block.name)])}</p>"
        kind = "png" if picture.data.startswith(b"\x89PNG") else "jpeg"
        kind = "gif" if picture.data.startswith(b"GIF") else kind
        source = f"data:image/{kind};base64,{base64.b64encode(picture.data).decode()}"
        words_below = self._spans(block.caption)
        caption = f'<div class="source">{words_below}</div>' if words_below else ""
        return f'<figure><img src="{source}" alt="{description}">{caption}</figure>'

    def _source(self, spans: Spans) -> str:
        if not spans:
            return ""
        lead = "" if words(spans).lstrip().lower().startswith("source") else "Source: "
        return f'<div class="source">{lead}{self._spans(spans)}</div>'


def _words(span: Span) -> str:
    text = escape(span.text)
    for wanted, tag in (
        (span.code, "code"),
        (span.italic, "em"),
        (span.bold, "strong"),
        (span.strike, "s"),
    ):
        if wanted:
            text = f"<{tag}>{text}</{tag}>"
    return f'<a href="{escape(span.url)}">{text}</a>' if span.url else text
