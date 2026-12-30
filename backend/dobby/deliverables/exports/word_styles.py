"""The look of exported Word documents, set in its styles so that people can restyle a document."""

from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.styles.style import CharacterStyle, ParagraphStyle

from .look import ACCENT, CODE_FONT, FAINT, HEADING_FONT, INK, QUIET, RULE, TEXT_FONT
from .word_parts import element

TEXT_WIDTH = Cm(16)
_HEADINGS = {
    1: (16, 22, 6),
    2: (13, 16, 4),
    3: (11, 12, 3),
    4: (10.5, 10, 2),
}  # size, before, after


def dress(document: Document) -> None:
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.5)
    section.top_margin, section.bottom_margin = Cm(2.4), Cm(2.2)
    section.header_distance = section.footer_distance = Cm(1.1)
    _text(document)
    _headings(document)
    _lists(document)
    _notes(document)
    _small_parts(document)


def _paragraph_style(document: Document, name: str, base: str = "Normal") -> ParagraphStyle:
    styles = document.styles
    if name in styles:
        style = styles[name]
    else:
        style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = styles[base]
    assert isinstance(style, ParagraphStyle)  # noqa: S101 (asked for by type)
    return style


def _character_style(document: Document, name: str) -> CharacterStyle:
    style = document.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
    assert isinstance(style, CharacterStyle)  # noqa: S101
    return style


def _font(
    style: CharacterStyle, name: str, size: float, colour: str = INK, *, bold: bool | None = None
) -> None:
    font = style.font
    font.name, font.size, font.bold = name, Pt(size), bold
    font.italic = None
    font.color.rgb = RGBColor.from_string(colour)
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for attribute in list(fonts.attrib):  # theme fonts would win over the names
        if "Theme" in attribute:
            del fonts.attrib[attribute]
    for script in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(script), name)


def _spacing(style: ParagraphStyle, before: float, after: float, lines: float = 1.0) -> None:
    layout = style.paragraph_format
    layout.space_before, layout.space_after = Pt(before), Pt(after)
    layout.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    layout.line_spacing = lines


def _text(document: Document) -> None:
    normal = _paragraph_style(document, "Normal")
    _font(normal, TEXT_FONT, 11)
    _spacing(normal, 0, 8, 1.22)
    normal.paragraph_format.widow_control = True
    title = _paragraph_style(document, "Title")
    _font(title, TEXT_FONT, 25)
    _spacing(title, 0, 14, 1.05)
    title.paragraph_format.keep_with_next = True
    _drop_border(title)
    quote = _paragraph_style(document, "Quote")
    _font(quote, TEXT_FONT, 11, QUIET)
    quote.font.italic = False
    _spacing(quote, 4, 10, 1.22)
    quote.paragraph_format.left_indent = Cm(0.9)
    quote.paragraph_format.right_indent = Cm(0.9)
    _border(quote, "left", 12, ACCENT, 10)


def _headings(document: Document) -> None:
    for level, (size, before, after) in _HEADINGS.items():
        style = _paragraph_style(document, f"Heading {level}")
        _font(style, HEADING_FONT, size, bold=True)
        _spacing(style, before, after, 1.05)
        style.paragraph_format.keep_with_next = True


def _lists(document: Document) -> None:
    for name in ("List Bullet", "List Number"):
        for level in ("", " 2", " 3"):
            style = _paragraph_style(document, f"{name}{level}")
            _spacing(style, 0, 3, 1.18)


def _notes(document: Document) -> None:
    note = _paragraph_style(document, "Endnote Text")
    note.element.set(qn("w:styleId"), "EndnoteText")
    _font(note, TEXT_FONT, 9)
    _spacing(note, 0, 4, 1.12)
    note.paragraph_format.left_indent = Cm(0.8)
    note.paragraph_format.first_line_indent = Cm(-0.8)
    note.paragraph_format.tab_stops.add_tab_stop(Cm(0.8), WD_TAB_ALIGNMENT.LEFT)
    reference = _character_style(document, "Endnote Reference")
    reference.element.set(qn("w:styleId"), "EndnoteReference")
    reference.font.superscript = True
    reference.font.color.rgb = RGBColor.from_string(ACCENT)
    link = _character_style(document, "Hyperlink")
    link.font.color.rgb = RGBColor.from_string(ACCENT)
    link.font.underline = True


def _small_parts(document: Document) -> None:
    caption = _paragraph_style(document, "Caption")
    _font(caption, HEADING_FONT, 10.5, bold=True)
    _spacing(caption, 10, 3, 1.05)
    caption.paragraph_format.keep_with_next = True
    source = _paragraph_style(document, "Source Line")
    _font(source, HEADING_FONT, 9, QUIET)
    _spacing(source, 3, 14, 1.05)
    cell = _paragraph_style(document, "Table Text")
    _font(cell, HEADING_FONT, 9.5)
    _spacing(cell, 3, 3, 1.05)
    code = _paragraph_style(document, "Code Block")
    _font(code, CODE_FONT, 8.5)
    _spacing(code, 4, 10, 1.1)
    _shade(code, FAINT)
    label = _paragraph_style(document, "Status Label")
    _font(label, HEADING_FONT, 10)
    _spacing(label, 0, 0, 1.15)
    label.paragraph_format.left_indent = Cm(0.3)
    label.paragraph_format.keep_with_next = True
    _shade(label, FAINT)
    _border(label, "left", 24, INK, 8)
    for name in ("Header", "Footer"):
        _font(_paragraph_style(document, name), HEADING_FONT, 9, QUIET)


def _border(style: ParagraphStyle, side: str, eighths: int, colour: str, space: int) -> None:
    _drop_border(style)
    borders = element("w:pBdr")
    borders.append(
        element(f"w:{side}", w_val="single", w_sz=eighths, w_space=space, w_color=colour)
    )
    _insert(style, borders)


def _drop_border(style: ParagraphStyle) -> None:
    for old in style.element.get_or_add_pPr().findall(qn("w:pBdr")):
        old.getparent().remove(old)


def _shade(style: ParagraphStyle, colour: str) -> None:
    _insert(style, element("w:shd", w_val="clear", w_color="auto", w_fill=colour))


def _insert(style: ParagraphStyle, made: object) -> None:
    """In the order the schema wants: borders, shading, then tabs, spacing and the rest."""
    properties = style.element.get_or_add_pPr()
    later = ("w:tabs", "w:spacing", "w:ind", "w:contextualSpacing", "w:jc", "w:outlineLvl")
    if made.tag == qn("w:pBdr"):  # ty: ignore[missing-attribute]
        later = ("w:shd", *later)
    following = next(
        (child for name in later if (child := properties.find(qn(name))) is not None), None
    )
    if following is None:
        properties.append(made)
    else:
        following.addprevious(made)


__all__ = ["RULE", "TEXT_WIDTH", "dress"]
