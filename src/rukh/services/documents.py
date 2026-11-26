"""Reading uploaded CVs and writing PDF and DOCX files (resume, cover letter, roadmap and ATS report)."""

from __future__ import annotations

import io
import re
import threading
import time
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, NoReturn, TypedDict

from rukh.config import PACKAGE_DIR
from rukh.domain.text import normalise

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PAGES = 10
# A small file can unpack into gigabytes (a "zip bomb"), so Rukh limits how much one upload may unpack.
MAX_EXPANDED_BYTES = 40 * 1024 * 1024
# Reading page content is slow work, so a PDF may hold at most this much page content (a long CV holds well under
# 1 MB) and reading one upload stops after READ_SECONDS, whatever the file contains.
MAX_PAGE_CONTENT_BYTES = 4 * 1024 * 1024
READ_SECONDS = 30.0
MAX_DOCX_PARTS = 400
_TOO_COMPLEX = 'This PDF is too complex to read. Save it again as a simpler PDF, or upload a DOCX file.'
FONT_DIR = PACKAGE_DIR / 'data' / 'fonts'


class DocumentError(Exception):
    """A problem with an uploaded file, with a message safe to show on screen."""


@dataclass(frozen=True, slots=True)
class Extracted:
    text: str
    pages: int
    kind: str


def extract_text(filename: str, data: bytes) -> Extracted:
    """Text from a PDF or DOCX file. Checks the size and the file signature, not only the extension."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError('The file is larger than 5 MB. Upload a smaller PDF or DOCX file.')
    name = filename.lower()
    if name.endswith('.pdf'):
        if not data.startswith(b'%PDF'):
            raise DocumentError('This file does not look like a PDF.')
        return _pdf_text(data)
    if name.endswith('.docx'):
        if not data.startswith(b'PK'):
            raise DocumentError('This file does not look like a Word document.')
        return _docx_text(data)
    raise DocumentError('Upload a PDF or DOCX file.')


# The reading budget. A small PDF can unpack into gigabytes (a "zip bomb"). While Rukh reads an upload, every part the
# PDF reader unpacks is counted against this budget, whatever filters, layout or tricks the file uses, and reading
# stops as soon as the budget runs out. Pictures are never unpacked to read text, so a large photo costs nothing.
# Other code that uses the PDF reader without a budget is not affected.
_budget = threading.local()
# At most two uploads are read at the same time, so a burst of heavy files cannot slow the whole app down.
_reading_slots = threading.BoundedSemaphore(2)
_ORIGINAL: dict[str, Callable[..., bytes]] = {}


class _TooComplex(Exception):
    """A PDF tried to unpack, or to show, more than the reading budget allows."""


def _stop() -> NoReturn:
    _budget.exceeded = True
    raise _TooComplex


def _left() -> int | None:
    """What is left of the budget, or None when no budget applies. Once the budget has run out, every further
    attempt to unpack anything stops at once."""
    left = getattr(_budget, 'left', None)
    if not isinstance(left, int):
        return None
    if left < 0 or getattr(_budget, 'exceeded', False):
        _stop()
    return left


def _spend(size: int) -> None:
    left = _left()
    if left is None:
        return
    _budget.left = left - size
    if size > left:
        _stop()


class _BoundedZlib:
    """Stands in for the zlib module inside the PDF reader."""

    error = zlib.error
    decompressobj = staticmethod(zlib.decompressobj)

    @staticmethod
    def decompress(data: bytes) -> bytes:
        left = _left()
        if left is None:
            return zlib.decompress(data)
        unpacker = zlib.decompressobj()
        out = unpacker.decompress(data, left + 1)
        _spend(len(out))
        if not unpacker.eof:
            _budget.left = left  # the reader will try again in its slower, forgiving way; count that attempt instead
            raise zlib.error('incomplete or truncated stream')
        return out


def _bounded_corrupted(data: bytes) -> bytes:
    """The PDF reader's fallback for a compressed part with a damaged checksum, with the budget applied."""
    left = _left()
    if left is None:
        return _ORIGINAL['corrupted'](data)
    unpacker = zlib.decompressobj()
    out = bytearray()
    index = 0
    try:
        for index in range(len(data)):  # one byte at a time, as the reader does, so the text before the damage is kept
            out += unpacker.decompress(data[index:index + 1], left - len(out) + 1)
            if len(out) > left or unpacker.unconsumed_tail:
                _spend(len(out) + 1)
    except zlib.error:
        if index < len(data) - 3:
            raise
    _spend(len(out))
    return bytes(out)


def _bounded_lzw(data: bytes) -> bytes:
    if _left() is None:
        return _ORIGINAL['lzw'](data)
    from pdfminer.lzw import LZWDecoder

    parts = []
    for part in LZWDecoder(io.BytesIO(data)).run():
        _spend(len(part))
        parts.append(part)
    return b''.join(parts)


def _bounded_runlength(data: bytes) -> bytes:
    left = _left()
    if left is None:
        return _ORIGINAL['runlength'](data)
    out = bytearray()
    index = 0
    while index < len(data):
        length = data[index]
        if length == 128:
            break
        if length < 128:
            out += data[index + 1:index + 2 + length]
            index += length + 2
        else:
            out += data[index + 1:index + 2] * (257 - length)
            index += 2
        if len(out) > left:
            _spend(len(out))
    _spend(len(out))
    return bytes(out)


def _bounded_fax(data: bytes, params: dict[str, object]) -> bytes:
    if _left() is None:
        return _ORIGINAL['fax'](data, params)
    # Fax-coded parts are only ever pictures, which Rukh does not unpack to read text. A page that asks for one to
    # be unpacked as text is refused, because its size cannot be checked before it is unpacked.
    _stop()


def _count_content(size: int) -> None:
    """Count page content as the reader starts on it, so too much content is refused before it is read."""
    left = getattr(_budget, 'content_left', None)
    if not isinstance(left, int):
        return
    _budget.content_left = left - size
    if size > left:
        _stop()


def _tick() -> None:
    """Called for every instruction on a page; checks the clock now and then."""
    deadline = getattr(_budget, 'deadline', None)
    if not isinstance(deadline, float):
        return
    _budget.ticks += 1
    if _budget.ticks % 256 == 0 and time.monotonic() > deadline:
        _stop()


def _install_pdf_limits() -> None:
    from pdfminer import pdfinterp, pdftypes

    if _ORIGINAL:
        return
    _ORIGINAL.update(corrupted=pdftypes.decompress_corrupted, lzw=pdftypes.lzwdecode,
                     runlength=pdftypes.rldecode, fax=pdftypes.ccittfaxdecode)
    vars(pdftypes).update(zlib=_BoundedZlib, decompress_corrupted=_bounded_corrupted, lzwdecode=_bounded_lzw,
                          rldecode=_bounded_runlength, ccittfaxdecode=_bounded_fax)

    parser = pdfinterp.PDFContentParser
    original_fill, original_next = parser.fillfp, parser.nextobject

    def fillfp(self: pdfinterp.PDFContentParser) -> bool:
        started = original_fill(self)
        if started and isinstance(self.fp, io.BytesIO):
            with self.fp.getbuffer() as view:
                _count_content(view.nbytes)
        return started

    def nextobject(self: pdfinterp.PDFContentParser) -> Any:
        _tick()
        return original_next(self)

    parser.fillfp = fillfp  # type: ignore[method-assign]
    parser.nextobject = nextobject  # type: ignore[method-assign, assignment]


@contextmanager
def _reading_budget(limit: int = MAX_EXPANDED_BYTES) -> Iterator[None]:
    _install_pdf_limits()
    if not _reading_slots.acquire(timeout=30):
        raise DocumentError('Rukh is busy reading other files. Try again in a minute.')
    _budget.left = limit
    _budget.content_left = MAX_PAGE_CONTENT_BYTES
    _budget.deadline = time.monotonic() + READ_SECONDS
    _budget.ticks = 0
    _budget.exceeded = False
    try:
        yield
    finally:
        _budget.left = _budget.content_left = _budget.deadline = None
        _reading_slots.release()


def check_docx_size(data: bytes) -> None:
    """Refuse a Word file with too many parts or parts that unpack into too much."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
    except (zipfile.BadZipFile, OSError) as error:
        raise DocumentError('Rukh could not read this Word document.') from error
    if len(parts) > MAX_DOCX_PARTS or sum(p.file_size for p in parts) > MAX_EXPANDED_BYTES:
        raise DocumentError('This Word document is too large to read. Save it again or upload a PDF file.')


def _page_count(pdf: object) -> int:
    from pdfminer.pdftypes import resolve1

    try:
        catalog = pdf.doc.catalog  # type: ignore[attr-defined]
        return int(resolve1(resolve1(catalog['Pages'])['Count']))
    except Exception:
        return 0


def _pdf_text(data: bytes) -> Extracted:
    import pdfplumber

    with _reading_budget():
        try:
            # Only the first pages are opened, so a PDF with thousands of pages costs no more than a short one.
            with pdfplumber.open(io.BytesIO(data), pages=list(range(1, MAX_PAGES + 1))) as pdf:
                text = '\n'.join(page.extract_text() or '' for page in pdf.pages)
                count = _page_count(pdf) or len(pdf.pages)
        except _TooComplex as error:
            raise DocumentError(_TOO_COMPLEX) from error
        except Exception as error:  # pdfminer raises many different errors for damaged files
            if getattr(_budget, 'exceeded', False):
                raise DocumentError(_TOO_COMPLEX) from error
            raise DocumentError('Rukh could not read this PDF. Try saving it again or upload a DOCX file.') from error
        if _budget.exceeded:  # the reader caught the stop itself and carried on
            raise DocumentError(_TOO_COMPLEX)
    if not text.strip():
        raise DocumentError('No text was found. Scanned CVs are not supported yet; upload a PDF with selectable text.')
    return Extracted(text, count, 'pdf')


def _docx_text(data: bytes) -> Extracted:
    import docx

    check_docx_size(data)
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as error:
        raise DocumentError('Rukh could not read this Word document.') from error
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    text = '\n'.join(p for p in parts if p.strip())
    if not text.strip():
        raise DocumentError('The document is empty.')
    return Extracted(text, max(1, round(len(text.split()) / 450)), 'docx')


_TOKEN = re.compile(r'[\w+#./-]+', re.UNICODE)


def find_skills(text: str, names: dict[str, str], max_words: int = 5) -> list[str]:
    """Catalogue skills named in free text, in order of first mention.

    ``names`` maps normalised skill names and aliases to skill keys. Short acronyms such as 'SEM' or 'HR' only
    count when written in capitals, so words like 'sem' in '7th sem' are not taken for skills.
    """
    raw = _TOKEN.findall(text)
    tokens = [normalise(t) for t in raw]
    found: list[str] = []
    seen: set[str] = set()
    i = 0
    while i < len(tokens):
        matched = 0
        for size in range(max_words, 0, -1):
            if i + size > len(tokens):
                continue
            phrase = ' '.join(t for t in tokens[i:i + size] if t)
            key = names.get(phrase)
            if key is None:
                continue
            if size == 1 and len(phrase) <= 3 and phrase.isalpha() and not raw[i].isupper():
                continue
            if key not in seen:
                seen.add(key)
                found.append(key)
            matched = size
            break
        i += matched or 1
    return found


# Writing documents


@dataclass(frozen=True, slots=True)
class Block:
    kind: str
    """title, subtitle, heading, para, bullet, row, small or space."""
    text: str = ''
    right: str = ''


class Template(TypedDict):
    pdf_body: str
    pdf_bold: str
    docx_font: str
    size: float
    title: float
    accent: tuple[float, float, float]
    center: bool


TEMPLATES: dict[str, Template] = {
    'classic': {'pdf_body': 'Times-Roman', 'pdf_bold': 'Times-Bold', 'docx_font': 'Georgia', 'size': 10.5,
                'title': 20, 'accent': (0, 0, 0), 'center': True},
    'modern': {'pdf_body': 'Geist', 'pdf_bold': 'Geist-SemiBold', 'docx_font': 'Calibri', 'size': 10,
               'title': 20, 'accent': (0, 0.44, 0.89), 'center': False},
    'compact': {'pdf_body': 'Geist', 'pdf_bold': 'Geist-SemiBold', 'docx_font': 'Calibri', 'size': 9,
                'title': 16, 'accent': (0, 0, 0), 'center': False},
    'letter': {'pdf_body': 'Times-Roman', 'pdf_bold': 'Times-Bold', 'docx_font': 'Georgia', 'size': 11.5,
               'title': 14, 'accent': (0, 0, 0), 'center': False},
    'report': {'pdf_body': 'Geist', 'pdf_bold': 'Geist-SemiBold', 'docx_font': 'Calibri', 'size': 10,
               'title': 18, 'accent': (0, 0.44, 0.89), 'center': False},
}


@cache
def _register_fonts() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont('Geist', str(FONT_DIR / 'Geist-Regular.ttf')))
    pdfmetrics.registerFont(TTFont('Geist-SemiBold', str(FONT_DIR / 'Geist-SemiBold.ttf')))
    pdfmetrics.registerFont(TTFont('Geist-Bold', str(FONT_DIR / 'Geist-Bold.ttf')))


def _for_font(text: str, font: str) -> str:
    """Escape for ReportLab markup and keep characters the built-in Times font can draw."""
    from xml.sax.saxutils import escape

    if font.startswith('Times'):
        allowed = []
        for ch in text:
            try:
                ch.encode('cp1252')
                allowed.append(ch)
            except UnicodeEncodeError:
                folded = unicodedata.normalize('NFKD', ch).encode('ascii', 'ignore').decode()
                allowed.append(folded or '?')
        text = ''.join(allowed)
    return escape(text)


def to_pdf(blocks: Iterable[Block], template: str = 'classic', title: str = 'Document') -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    _register_fonts()
    t = TEMPLATES.get(template, TEMPLATES['classic'])
    body, bold, size = t['pdf_body'], t['pdf_bold'], float(t['size'])
    accent = colors.Color(*t['accent'])
    grey = colors.Color(0.39, 0.39, 0.4)
    align = TA_CENTER if t['center'] else TA_LEFT
    styles = {
        'title': ParagraphStyle('title', fontName=bold, fontSize=t['title'], leading=t['title'] * 1.2, alignment=align,
                                spaceAfter=2),
        'subtitle': ParagraphStyle('subtitle', fontName=body, fontSize=size - 1, leading=(size - 1) * 1.35,
                                   textColor=grey, alignment=align, spaceAfter=6),
        'heading': ParagraphStyle('heading', fontName=bold, fontSize=size, leading=size * 1.3, textColor=accent,
                                  spaceBefore=8, spaceAfter=2),
        'para': ParagraphStyle('para', fontName=body, fontSize=size, leading=size * 1.4, spaceAfter=3),
        'bullet': ParagraphStyle('bullet', fontName=body, fontSize=size, leading=size * 1.35, leftIndent=10,
                                 bulletIndent=0, spaceAfter=1),
        'small': ParagraphStyle('small', fontName=body, fontSize=size - 1, leading=(size - 1) * 1.35, textColor=grey),
        'row_left': ParagraphStyle('row_left', fontName=bold, fontSize=size, leading=size * 1.35),
        'row_right': ParagraphStyle('row_right', fontName=body, fontSize=size - 0.5, leading=size * 1.35,
                                    textColor=grey, alignment=2),
    }
    story: list = []
    width = A4[0] - 36 * mm
    for block in blocks:
        text = _for_font(block.text, body)
        if block.kind == 'heading':
            story.append(Paragraph(_for_font(block.text.upper() if template == 'classic' else block.text, bold),
                                   styles['heading']))
            story.append(HRFlowable(width='100%', thickness=0.6, color=colors.Color(0.8, 0.8, 0.82), spaceAfter=3))
        elif block.kind == 'row':
            table = Table([[Paragraph(_for_font(block.text, bold), styles['row_left']),
                            Paragraph(_for_font(block.right, body), styles['row_right'])]],
                          colWidths=[width * 0.7, width * 0.3])
            table.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                                       ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
                                       ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
            story.append(table)
        elif block.kind == 'bullet':
            story.append(Paragraph(text, styles['bullet'], bulletText='•'))
        elif block.kind == 'space':
            story.append(Spacer(1, size))
        else:
            style = styles.get(block.kind, styles['para'])
            story.append(Paragraph(text.replace('\n', '<br/>'), style))
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                                 bottomMargin=16 * mm, title=title, author='Rukh', creator='Rukh')
    document.build(story)
    return buffer.getvalue()


_XML_BAD = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def to_docx(blocks: Iterable[Block], template: str = 'classic', title: str = 'Document') -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.shared import Pt, RGBColor

    # Word files cannot hold most control characters, which can arrive in pasted text, so they are dropped here.
    blocks = [replace(b, text=_XML_BAD.sub('', b.text), right=_XML_BAD.sub('', b.right)) for b in blocks]
    t = TEMPLATES.get(template, TEMPLATES['classic'])
    size = float(t['size'])
    document = docx.Document()
    document.core_properties.title = _XML_BAD.sub('', title)
    document.core_properties.author = ''
    section = document.sections[0]
    normal = document.styles['Normal']
    normal.font.name = t['docx_font']
    normal.font.size = Pt(size)
    usable = int(section.page_width or 0) - int(section.left_margin or 0) - int(section.right_margin or 0)
    accent = RGBColor(*(round(c * 255) for c in t['accent']))
    for block in blocks:
        if block.kind == 'space':
            document.add_paragraph()
            continue
        if block.kind == 'bullet':
            paragraph = document.add_paragraph(block.text, style='List Bullet')
            paragraph.paragraph_format.space_after = Pt(1)
            continue
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(2)
        if block.kind == 'row':
            paragraph.paragraph_format.tab_stops.add_tab_stop(usable, WD_TAB_ALIGNMENT.RIGHT)
            run = paragraph.add_run(block.text)
            run.bold = True
            paragraph.add_run(f'\t{block.right}')
            continue
        run = paragraph.add_run(block.text.upper() if block.kind == 'heading' and template == 'classic' else block.text)
        if block.kind == 'title':
            run.bold = True
            run.font.size = Pt(t['title'])
        elif block.kind == 'subtitle':
            run.font.size = Pt(size - 1)
            run.font.color.rgb = RGBColor(0x63, 0x63, 0x66)
        elif block.kind == 'heading':
            run.bold = True
            run.font.color.rgb = accent
            paragraph.paragraph_format.space_before = Pt(8)
        elif block.kind == 'small':
            run.font.size = Pt(size - 1)
            run.font.color.rgb = RGBColor(0x63, 0x63, 0x66)
        if block.kind in ('title', 'subtitle') and t['center']:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def to_text(blocks: Iterable[Block]) -> str:
    lines: list[str] = []
    for block in blocks:
        if block.kind == 'heading':
            lines.extend(['', block.text.upper()])
        elif block.kind == 'row':
            lines.append(f'{block.text}    {block.right}'.rstrip())
        elif block.kind == 'bullet':
            lines.append(f'• {block.text}')
        elif block.kind == 'space':
            lines.append('')
        else:
            lines.append(block.text)
    return '\n'.join(lines).strip() + '\n'


def page_count(pdf: bytes) -> int:
    """Pages in a PDF made by to_pdf. Page dictionaries are never compressed there, so a count is reliable."""
    import re

    return max(1, len(re.findall(rb'/Type\s*/Page(?![a-zA-Z])', pdf)))
