"""The look of exported Word documents, set in its styles so that people can restyle a document.

With a template that somebody gave, its own styles count. Only those that it does not have are
added, in its colours and typefaces.
"""

from dataclasses import dataclass
from typing import Any

from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.parts.numbering import NumberingPart
from docx.shared import Cm, Length, Pt, RGBColor
from docx.styles.style import CharacterStyle, ParagraphStyle

from dobby.contract import Look

from .look import (
    CODE_FONT,
    OWN,
    TEXT_FONT,
    Palette,
    accents_of,
    colours_of,
    palette_from,
)
from .word_parts import element

_TEXT_WIDTH = Cm(16)
_HEADINGS = {
    1: (16, 22, 6),
    2: (13, 16, 4),
    3: (11, 12, 3),
    4: (10.5, 10, 2),
}  # size, before, after
_LISTS = ("List Bullet", "List Number")
_LEVELS = ("", " 2", " 3")
_NUMBERING = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"


@dataclass(frozen=True)
class Dressed:
    """What the writer has to know, besides the names of the styles."""

    palette: Palette
    width: Length  # of the text


def dress(document: Document, look: Look | None = None) -> Dressed:
    if look is None:
        _page(document)
        _Tailor(document, TEXT_FONT, OWN, is_given=False).dress()
        return Dressed(OWN, _TEXT_WIDTH)
    colours = colours_of(look)
    ink = colours.get("dk1", "000000")
    palette = palette_from(accents_of(colours), ink, "FFFFFF", look.heading.face or OWN.font)
    _Tailor(document, look.body.face or TEXT_FONT, palette, is_given=True).dress()
    _number_lists(document)
    _name_for_notes(document)
    section = document.sections[0]
    sides = (section.left_margin or 0) + (section.right_margin or 0) + (section.gutter or 0)
    return Dressed(palette, Length((section.page_width or Cm(21)) - sides))


def _page(document: Document) -> None:
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.5)
    section.top_margin, section.bottom_margin = Cm(2.4), Cm(2.2)
    section.header_distance = section.footer_distance = Cm(1.1)


class _Tailor:
    def __init__(
        self, document: Document, text_font: str, palette: Palette, *, is_given: bool
    ) -> None:
        self._styles = document.styles
        self._text_font = text_font
        self._palette = palette
        self._is_given = is_given

    def dress(self) -> None:
        self._text()
        self._headings()
        self._lists()
        self._notes()
        self._small_parts()

    def _paragraph(self, name: str) -> ParagraphStyle | None:
        """None for one that the template has: it stays as it is."""
        there = _named(self._styles, name)
        if there is not None and self._is_given:
            return None
        if name in self._styles:
            style = self._styles[name]
        else:
            style = self._styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            style.base_style = self._styles["Normal"]
        assert isinstance(style, ParagraphStyle)  # noqa: S101 (asked for by type)
        return style

    def _character(self, name: str) -> CharacterStyle | None:
        if _named(self._styles, name) is not None:
            return None
        style = self._styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        assert isinstance(style, CharacterStyle)  # noqa: S101
        return style

    def _font(
        self,
        style: CharacterStyle,
        name: str,
        size: float,
        colour: str = "",
        *,
        bold: bool | None = None,
    ) -> None:
        font = style.font
        font.name, font.size, font.bold = name, Pt(size), bold
        font.italic = None
        font.color.rgb = RGBColor.from_string(colour or self._palette.ink)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attribute in list(fonts.attrib):  # theme fonts would win over the names
            if "Theme" in attribute:
                del fonts.attrib[attribute]
        for script in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(script), name)

    def _text(self) -> None:
        palette, face = self._palette, self._text_font
        if normal := self._paragraph("Normal"):
            self._font(normal, face, 11)
            _spacing(normal, 0, 8, 1.22)
            normal.paragraph_format.widow_control = True
        if title := self._paragraph("Title"):
            self._font(title, palette.font if self._is_given else face, 25)
            _spacing(title, 0, 14, 1.05)
            title.paragraph_format.keep_with_next = True
            _drop_border(title)
        if quote := self._paragraph("Quote"):
            self._font(quote, face, 11, palette.quiet)
            quote.font.italic = False
            _spacing(quote, 4, 10, 1.22)
            quote.paragraph_format.left_indent = Cm(0.9)
            quote.paragraph_format.right_indent = Cm(0.9)
            _border(quote, "left", 12, palette.accent, 10)

    def _headings(self) -> None:
        for level, (size, before, after) in _HEADINGS.items():
            if style := self._paragraph(f"Heading {level}"):
                self._font(style, self._palette.font, size, bold=True)
                _spacing(style, before, after, 1.05)
                style.paragraph_format.keep_with_next = True
                if self._is_given:  # Word finds the parts of a document by this
                    outline = element("w:outlineLvl", w_val=level - 1)
                    style.element.get_or_add_pPr().append(outline)

    def _lists(self) -> None:
        for name in _LISTS:
            for level in _LEVELS:
                if style := self._paragraph(f"{name}{level}"):
                    _spacing(style, 0, 3, 1.18)
        if self._is_given:
            for depth, level in enumerate(_LEVELS):
                if style := self._paragraph(f"List Continue{level}"):
                    _spacing(style, 0, 3, 1.18)
                    style.paragraph_format.left_indent = _indent(depth)

    def _notes(self) -> None:
        if note := self._paragraph("Endnote Text"):
            note.element.set(qn("w:styleId"), "EndnoteText")
            self._font(note, self._text_font, 9)
            _spacing(note, 0, 4, 1.12)
            note.paragraph_format.left_indent = Cm(0.8)
            note.paragraph_format.first_line_indent = Cm(-0.8)
            note.paragraph_format.tab_stops.add_tab_stop(Cm(0.8), WD_TAB_ALIGNMENT.LEFT)
        if reference := self._character("Endnote Reference"):
            reference.element.set(qn("w:styleId"), "EndnoteReference")
            reference.font.superscript = True
            reference.font.color.rgb = RGBColor.from_string(self._palette.accent)
        if link := self._character("Hyperlink"):
            link.font.color.rgb = RGBColor.from_string(self._palette.accent)
            link.font.underline = True

    def _small_parts(self) -> None:
        palette = self._palette
        if caption := self._paragraph("Caption"):
            self._font(caption, palette.font, 10.5, bold=True)
            _spacing(caption, 10, 3, 1.05)
            caption.paragraph_format.keep_with_next = True
        if source := self._paragraph("Source Line"):
            self._font(source, palette.font, 9, palette.quiet)
            _spacing(source, 3, 14, 1.05)
        if cell := self._paragraph("Table Text"):
            self._font(cell, palette.font, 9.5)
            _spacing(cell, 3, 3, 1.05)
        if code := self._paragraph("Code Block"):
            self._font(code, CODE_FONT, 8.5)
            _spacing(code, 4, 10, 1.1)
            _shade(code, palette.faint)
        if label := self._paragraph("Status Label"):
            self._font(label, palette.font, 10)
            _spacing(label, 0, 0, 1.15)
            label.paragraph_format.left_indent = Cm(0.3)
            label.paragraph_format.keep_with_next = True
            _shade(label, palette.faint)
            _border(label, "left", 24, palette.ink, 8)
        for name in ("Header", "Footer"):
            if style := self._paragraph(name):
                self._font(style, palette.font, 9, palette.quiet)


# --- what a template may lack -----------------------------------------------------------------


def _named(styles: Any, name: str) -> Any:
    """The style with this name. Word writes some of them with a small letter."""
    for style in styles.element.style_lst:
        if style.name_val is not None and style.name_val.casefold() == name.casefold():
            return style
    return None


def _number_lists(document: Document) -> None:
    """List styles that have no numbers or bullets of their own get them."""
    numbering = _numbering(document)
    for name in _LISTS:
        styles = [_named(document.styles, f"{name}{level}") for level in _LEVELS]
        if all(style.find(f".//{qn('w:numId')}") is not None for style in styles):
            continue
        for depth, style in enumerate(styles):
            if style.find(f".//{qn('w:numId')}") is None:
                properties = element("w:numPr")
                number = _new_list(numbering, depth, is_ordered=name == "List Number")
                properties.append(element("w:numId", w_val=number))
                style.get_or_add_pPr()._insert_numPr(properties)  # noqa: SLF001


def _numbering(document: Document) -> Any:
    part = document.part
    if not any(each.reltype == RT.NUMBERING for each in part.rels.values()):
        root = parse_xml(f"<w:numbering {nsdecls('w')}/>")
        made = NumberingPart(PackURI("/word/numbering.xml"), _NUMBERING, root, part.package)
        part.relate_to(made, RT.NUMBERING)
    return part.numbering_part.element


def _new_list(numbering: Any, depth: int, *, is_ordered: bool) -> int:
    taken = [int(n.get(qn("w:abstractNumId"))) for n in numbering.findall(qn("w:abstractNum"))]
    number = max(taken, default=-1) + 1
    abstract = element("w:abstractNum", w_abstractNumId=number)
    level = element("w:lvl", w_ilvl=0)
    level.append(element("w:start", w_val=1))
    level.append(element("w:numFmt", w_val="decimal" if is_ordered else "bullet"))
    level.append(element("w:lvlText", w_val="%1." if is_ordered else "•"))
    level.append(element("w:lvlJc", w_val="left"))
    properties = element("w:pPr")
    left = _indent(depth)
    properties.append(element("w:ind", w_left=left.twips, w_hanging=_indent(0).twips))
    level.append(properties)
    abstract.extend([element("w:multiLevelType", w_val="singleLevel"), level])
    first = numbering.find(qn("w:num"))
    if first is None:
        numbering.append(abstract)
    else:
        first.addprevious(abstract)
    return numbering.add_num(number).numId


def _indent(depth: int) -> Length:
    return Cm(0.63 * (depth + 1))


def _name_for_notes(document: Document) -> None:
    """Notes and links ask for their styles by id, and Word's ids are in the user's language."""
    for name in ("Endnote Text", "Endnote Reference", "Hyperlink"):
        style = _named(document.styles, name)
        old, new = style.get(qn("w:styleId")), name.replace(" ", "")
        if old == new:
            continue
        roots = [document.styles.element]
        kinds = (RT.HEADER, RT.FOOTER)
        roots += [
            each.target_part._element  # noqa: SLF001
            for each in document.part.rels.values()
            if each.reltype in kinds
        ]
        style.set(qn("w:styleId"), new)
        for root in roots:
            for tag in ("w:rStyle", "w:pStyle", "w:basedOn", "w:link", "w:next"):
                for node in root.iter(qn(tag)):
                    if node.get(qn("w:val")) == old:
                        node.set(qn("w:val"), new)


# --- parts of a style -------------------------------------------------------------------------


def _spacing(style: ParagraphStyle, before: float, after: float, lines: float = 1.0) -> None:
    layout = style.paragraph_format
    layout.space_before, layout.space_after = Pt(before), Pt(after)
    layout.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    layout.line_spacing = lines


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
