"""Health History snapshot as PDF. Same paper-and-sage look as the adminapi daily report PDF."""

import io
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.allgreen.serviceapi.backend.usecase.health_snapshot_content import (
    ACTION_MARK_COLOR,
    ACTION_STATUS_COLORS,
    FUTURE_COLOR,
    GREEN,
    GREEN_DARK,
    GREEN_LINE,
    GREEN_PALE,
    GREEN_SOFT,
    GREEN_WASH,
    INK,
    MUTED,
    NO_EVENTS,
    STATUS_COLORS,
    STATUS_LABELS,
    STATUS_TEXT_COLORS,
    STATUSES,
    SUMMARY,
    TITLE,
    WHITE,
    action_marks,
    axis_ticks,
    bar_parts,
    fmt_duration,
    future_left,
    journal_cards,
    snapshot_subtitle,
    snapshot_title,
)
_PAGE_W, _PAGE_H = A4
_HEADER_H = 78
_FOOTER_H = 46
_MARGIN_X = 18 * mm
# Messages are shown in full; this only guards against pathological payloads.
_MAX_MESSAGE_CHARS = 20000
_KEEP_TOGETHER_CHARS = 1200

# Helvetica has no Cyrillic. Service names and check messages often do.
_FONT_CANDIDATES = (
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
)
_fonts: tuple[str, str] | None = None


def _font_names() -> tuple[str, str]:
    global _fonts
    if _fonts is not None:
        return _fonts
    _fonts = ("Helvetica", "Helvetica-Bold")
    for regular, bold in _FONT_CANDIDATES:
        if not (os.path.isfile(regular) and os.path.isfile(bold)):
            continue
        try:
            pdfmetrics.registerFont(TTFont("AllgreenSans", regular))
            pdfmetrics.registerFont(TTFont("AllgreenSans-Bold", bold))
        except Exception:
            continue
        _fonts = ("AllgreenSans", "AllgreenSans-Bold")
        break
    return _fonts


def _c(hex_value: str):
    return colors.HexColor(hex_value)


def _text(value, limit: int = 600) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    return escape(text).replace("\n", "<br/>")


def _leaf(canvas, x, y, size, fill, vein):
    path = canvas.beginPath()
    path.moveTo(x, y)
    path.curveTo(x - size * 0.05, y + size * 0.75, x + size * 0.35, y + size, x + size, y + size)
    path.curveTo(x + size * 0.95, y + size * 0.35, x + size * 0.65, y - size * 0.05, x, y)
    path.close()
    canvas.setFillColor(fill)
    canvas.drawPath(path, fill=1, stroke=0)
    canvas.setStrokeColor(vein)
    canvas.setLineWidth(1)
    canvas.line(x + size * 0.08, y + size * 0.08, x + size * 0.85, y + size * 0.85)


def _gear(canvas, cx, cy, radius, fill, hole, teeth=8):
    canvas.saveState()
    canvas.setFillColor(fill)
    for index in range(teeth):
        canvas.saveState()
        canvas.translate(cx, cy)
        canvas.rotate(index * 360.0 / teeth)
        canvas.rect(-radius * 0.17, radius * 0.7, radius * 0.34, radius * 0.42, fill=1, stroke=0)
        canvas.restoreState()
    canvas.circle(cx, cy, radius * 0.82, fill=1, stroke=0)
    canvas.setFillColor(hole)
    canvas.circle(cx, cy, radius * 0.34, fill=1, stroke=0)
    canvas.restoreState()


def _wave(canvas, base, amplitude, fill):
    width = _PAGE_W
    path = canvas.beginPath()
    path.moveTo(0, 0)
    path.lineTo(0, base)
    path.curveTo(width * 0.2, base + amplitude, width * 0.35, base - amplitude, width * 0.55, base)
    path.curveTo(width * 0.75, base + amplitude, width * 0.9, base - amplitude * 0.5, width, base + amplitude * 0.3)
    path.lineTo(width, 0)
    path.close()
    canvas.setFillColor(fill)
    canvas.drawPath(path, fill=1, stroke=0)


def _decorate(subtitle: str):
    regular, bold = _font_names()

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(_c(GREEN_WASH))
        canvas.rect(0, 0, _PAGE_W, _PAGE_H, fill=1, stroke=0)

        top = _PAGE_H - _HEADER_H
        canvas.setFillColor(_c(GREEN))
        canvas.rect(0, top, _PAGE_W, _HEADER_H, fill=1, stroke=0)
        canvas.setFillColor(_c(GREEN_DARK))
        canvas.rect(0, top, _PAGE_W, 4, fill=1, stroke=0)
        _leaf(canvas, _MARGIN_X, top + 22, 30, _c(GREEN_SOFT), _c(GREEN_DARK))
        canvas.setFillColor(colors.white)
        canvas.setFont(bold, 20)
        canvas.drawString(_MARGIN_X + 42, top + 42, TITLE)
        canvas.setFillColor(_c(GREEN_PALE))
        canvas.setFont(regular, 10)
        canvas.drawString(_MARGIN_X + 42, top + 24, subtitle[:110])
        _gear(canvas, _PAGE_W - _MARGIN_X - 22, top + 40, 20, _c(GREEN_DARK), _c(GREEN))
        _gear(canvas, _PAGE_W - _MARGIN_X - 52, top + 22, 11, _c(GREEN_SOFT), _c(GREEN))
        _leaf(canvas, _PAGE_W - _MARGIN_X - 86, top + 34, 16, _c(GREEN_PALE), _c(GREEN_SOFT))

        _wave(canvas, 28, 7, _c(GREEN_SOFT))
        _wave(canvas, 18, -6, _c(GREEN))
        canvas.setFillColor(colors.white)
        canvas.setFont(regular, 8)
        canvas.drawString(_MARGIN_X, 8, "Allgreen")
        canvas.drawRightString(_PAGE_W - _MARGIN_X, 8, f"Page {doc.page}")
        canvas.restoreState()

    return draw


class _Pill(Flowable):
    """Coloured status label, same tones as the Health History bar."""

    def __init__(self, status: str, width: float = 56, height: float = 14, label: str = None, color: str = None):
        super().__init__()
        self.status = status if status in STATUS_LABELS else "unknown"
        self.label = label or STATUS_LABELS[self.status]
        self.color = color or STATUS_COLORS[self.status]
        self.width = width
        self.height = height

    def wrap(self, available_width, available_height):
        return self.width, self.height

    def draw(self):
        _regular, bold = _font_names()
        canvas = self.canv
        canvas.setFillColor(_c(self.color))
        canvas.roundRect(0, 0, self.width, self.height, self.height / 2, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont(bold, 7.5)
        canvas.drawCentredString(self.width / 2, self.height / 2 - 2.6, self.label.upper())


class _DayBar(Flowable):
    """The day as one horizontal bar of status segments, with a local-time axis."""

    _BAR_H = 7
    _AXIS_H = 12

    def __init__(self, journal: dict, width: float):
        super().__init__()
        self.journal = journal
        self.width = width
        self.height = self._BAR_H + self._AXIS_H

    def wrap(self, available_width, available_height):
        return self.width, self.height

    def draw(self):
        regular, _bold = _font_names()
        canvas = self.canv
        bar_y = self._AXIS_H
        canvas.saveState()
        clip = canvas.beginPath()
        clip.roundRect(0, bar_y, self.width, self._BAR_H, 2)
        canvas.clipPath(clip, stroke=0, fill=0)
        canvas.setFillColor(_c(STATUS_COLORS["unknown"]))
        canvas.rect(0, bar_y, self.width, self._BAR_H, fill=1, stroke=0)
        for part in bar_parts(self.journal):
            canvas.setFillColor(_c(STATUS_COLORS[part.status]))
            canvas.rect(self.width * part.left / 100, bar_y, max(0.6, self.width * part.width / 100), self._BAR_H,
                        fill=1, stroke=0)
        future = future_left(self.journal)
        if future < 100:
            left = self.width * future / 100
            canvas.setFillColor(_c(FUTURE_COLOR))
            canvas.rect(left, bar_y, self.width - left, self._BAR_H, fill=1, stroke=0)
        canvas.setFillColor(_c(ACTION_MARK_COLOR))
        for mark in action_marks(self.journal):
            canvas.rect(self.width * mark.left / 100, bar_y, max(1.2, self.width * mark.width / 100), self._BAR_H,
                        fill=1, stroke=0)
        canvas.restoreState()

        canvas.setFillColor(_c(MUTED))
        canvas.setFont(regular, 7.5)
        ticks = axis_ticks(self.journal)
        for index, (label, left) in enumerate(ticks):
            x = self.width * left / 100
            if index == 0:
                canvas.drawString(x, 2, label)
            elif index == len(ticks) - 1:
                canvas.drawRightString(x, 2, label)
            else:
                canvas.drawCentredString(x, 2, label)


def _styles() -> dict:
    regular, bold = _font_names()
    return {
        "section": ParagraphStyle("section", fontName=bold, fontSize=15, leading=19, textColor=_c(GREEN_DARK)),
        "sub": ParagraphStyle("sub", fontName=bold, fontSize=11.5, leading=15, textColor=_c(INK)),
        "body": ParagraphStyle("body", fontName=regular, fontSize=9.5, leading=13, textColor=_c(INK)),
        "muted": ParagraphStyle("muted", fontName=regular, fontSize=8.5, leading=11, textColor=_c(MUTED)),
        "cell": ParagraphStyle("cell", fontName=regular, fontSize=8.5, leading=11, textColor=_c(INK)),
        "name": ParagraphStyle("name", fontName=bold, fontSize=9.5, leading=12, textColor=_c(INK)),
        "time": ParagraphStyle("time", fontName=regular, fontSize=8.5, leading=11, textColor=_c(MUTED),
                               alignment=2),
        "message": ParagraphStyle("message", fontName=regular, fontSize=8.5, leading=11.5, textColor=_c(INK),
                                  leftIndent=64, spaceBefore=2),
        "big": ParagraphStyle("big", fontName=bold, fontSize=17, leading=21, alignment=TA_CENTER),
        "label": ParagraphStyle("label", fontName=bold, fontSize=8, leading=10, alignment=TA_CENTER,
                                textColor=_c(INK)),
    }


def _summary_cards(journal: dict, styles: dict, width: float) -> Table:
    gap = 8
    card_w = (width - gap * 3) / 4
    row = []
    widths = []
    for index, (status, label, key) in enumerate(SUMMARY):
        big = ParagraphStyle(f"big_{status}", parent=styles["big"], textColor=_c(STATUS_TEXT_COLORS[status]))
        card = Table(
            [[Paragraph(fmt_duration(journal.get(key)), big)], [Paragraph(label.upper(), styles["label"])]],
            colWidths=[card_w],
        )
        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _c(WHITE)),
            ("BOX", (0, 0), (-1, -1), 0.6, _c(GREEN_LINE)),
            ("LINEABOVE", (0, 0), (-1, 0), 2, _c(STATUS_COLORS[status])),
            ("ROUNDEDCORNERS", [8, 8, 8, 8]),
            ("TOPPADDING", (0, 0), (-1, 0), 10),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
        ]))
        if index:
            row.append("")
            widths.append(gap)
        row.append(card)
        widths.append(card_w)
    outer = Table([row], colWidths=widths)
    outer.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return outer


def _legend(styles: dict) -> Paragraph:
    items = [
        f'<font color="{STATUS_COLORS[status]}">●</font> {STATUS_LABELS[status]}' for status in STATUSES
    ]
    items.append(f'<font color="{ACTION_MARK_COLOR}">●</font> Action')
    items.append('<font color="#d9dcda">●</font> Not yet')
    return Paragraph("&nbsp;&nbsp;&nbsp;".join(items), styles["muted"])


def _head_table(cells: list, width: float) -> Table:
    head = Table([cells], colWidths=[64, width - 64 - 110, 110])
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return head


def _problem_block(row, styles: dict, width: float) -> tuple[list, int]:
    head = _head_table([
        _Pill(row.status),
        Paragraph(_text(row.name, 300), styles["name"]),
        Paragraph(f"{escape(row.range)}<br/><b>{escape(row.duration)}</b>", styles["time"]),
    ], width)
    block = [head]
    if row.message.strip():
        block.append(Paragraph(_text(row.message, _MAX_MESSAGE_CHARS), styles["message"]))
    return block, len(row.message)


def _action_block(row, styles: dict, width: float) -> tuple[list, int]:
    color = ACTION_STATUS_COLORS[row.status]
    head = _head_table([
        _Pill("unknown", label=row.label, color=GREEN_DARK),
        Paragraph(_text(row.name, 300), styles["name"]),
        Paragraph(f"{escape(row.range)}<br/><b>{escape(row.duration)}</b><br/>"
                  f'<font color="{color}"><b>{escape(row.status_label)}</b></font>', styles["time"]),
    ], width)
    lines = "<br/>".join(
        f'<font color="{MUTED}">{escape(label)}:</font> {_text(value, _MAX_MESSAGE_CHARS)}'
        for label, value in row.fields
    )
    return [head, Paragraph(lines, styles["message"])], sum(len(value) for _label, value in row.fields)


def _events(journal: dict, styles: dict, width: float) -> list:
    cards = journal_cards(journal)
    if not cards:
        return [Paragraph(escape(NO_EVENTS), styles["body"])]
    story = []
    for kind, row in cards:
        block, size = _problem_block(row, styles, width) if kind == "problem" else _action_block(row, styles, width)
        # A long message must be free to split across pages.
        if size < _KEEP_TOGETHER_CHARS:
            story.append(KeepTogether(block))
        else:
            story.extend(block)
        story.append(HRFlowable(width="100%", thickness=0.4, color=_c(GREEN_LINE), spaceBefore=6, spaceAfter=6))
    return story


def render_pdf(journal: dict, generated_at: str | None = None) -> bytes:
    """journal is the service_history JSON plus service, category and kind."""
    styles = _styles()
    title = snapshot_title(journal)
    subtitle = snapshot_subtitle(journal)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN_X,
        rightMargin=_MARGIN_X,
        topMargin=_HEADER_H + 22,
        bottomMargin=_FOOTER_H + 14,
        title=f"{TITLE}: {title}",
        author="Allgreen",
        subject=subtitle,
    )
    width = doc.width
    story = [
        Paragraph(_text(title, 200), styles["section"]),
        Paragraph(f"Day <b>{escape(str(journal.get('day') or ''))}</b>, "
                  f"timezone <b>{escape(str(journal.get('tz') or ''))}</b>", styles["body"]),
        HRFlowable(width="100%", thickness=1, color=_c(GREEN_SOFT), spaceBefore=6, spaceAfter=10),
        _summary_cards(journal, styles, width),
        Spacer(1, 14),
        Paragraph("Day", styles["sub"]),
        Spacer(1, 6),
        _DayBar(journal, width),
        Spacer(1, 4),
        _legend(styles),
        Spacer(1, 14),
        *_events(journal, styles, width),
    ]
    if generated_at:
        story += [Spacer(1, 10), Paragraph(f"Generated {escape(generated_at)}.", styles["muted"])]
    draw = _decorate(subtitle)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return buffer.getvalue()
