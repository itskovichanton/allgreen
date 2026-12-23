"""Daily report PDF. The Allgreen look (header, leaf, gear, wave) is drawn here; the logo file is not in the image."""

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

from src.allgreen.adminapi.backend.usecase.daily_report_content import (
    ACTION_LABELS,
    ACTION_STATUS_LABELS,
    STATUS_LABELS,
    STATUS_SUMMARY,
    TONE_LABELS,
    TONES,
    action_details,
    card_name,
    fmt_duration,
    fmt_short,
    fmt_stamp,
    health_counts,
    health_heading,
    health_rows,
    parse_iso,
    section_heading,
    section_set,
    span_seconds,
    totals,
    window_label,
)

# Paper-and-sage palette. The email keeps the brighter UI greens.
GREEN = "#5d7364"
GREEN_DARK = "#3f5246"
GREEN_SOFT = "#8a9a90"
GREEN_PALE = "#eef1ee"
GREEN_WASH = "#f6f7f5"
GREEN_LINE = "#d5dbd6"
INK = "#2c312e"
MUTED = "#6d746f"
WHITE = "#ffffff"

TONE_COLORS = {
    "success": "#4f6f58",
    "overdue": "#8a7048",
    "error": "#8a5854",
    "waiting": "#6f7572",
}
TONE_BACKGROUNDS = {
    "success": "#f1f4f1",
    "overdue": "#f5f2ec",
    "error": "#f5f0ef",
    "waiting": "#f2f3f3",
}
# Muted counterparts of the Health History bar colors.
HEALTH_COLORS = {
    "ok": "#6d8a74",
    "warning": "#b08958",
    "error": "#9a6a66",
    "unknown": "#c5cbc6",
}
ACTION_STATUS_COLORS = {
    "running": GREEN,
    "done": HEALTH_COLORS["ok"],
    "failed": HEALTH_COLORS["error"],
}

_PAGE_W, _PAGE_H = A4
_HEADER_H = 78
_FOOTER_H = 46
_MARGIN_X = 18 * mm
_MAX_CELL_CHARS = 700

# Helvetica has no Cyrillic. Service names and step results often do.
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


def _text(value, limit: int = _MAX_CELL_CHARS) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    return escape(text).replace("\n", "<br/>")


def _compact(value, limit: int) -> str:
    """One line for a health message or action log. Tracebacks stay readable in a table cell."""
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        text = text[:limit] + "…"
    return escape(text)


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


def _decorate(window: str):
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
        canvas.drawString(_MARGIN_X + 42, top + 42, "Allgreen daily report")
        canvas.setFillColor(_c(GREEN_PALE))
        canvas.setFont(regular, 10)
        canvas.drawString(_MARGIN_X + 42, top + 24, window)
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
    """Coloured status label. Checklist tones by default; health and action rows pass label and color."""

    def __init__(self, tone: str, width: float = 52, height: float = 14, label: str = None, color: str = None):
        super().__init__()
        self.tone = tone if tone in TONE_COLORS else "waiting"
        self.width = width
        self.height = height
        self.label = label if label is not None else TONE_LABELS[self.tone]
        self.color = color or TONE_COLORS[self.tone]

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


class _StatusBar(Flowable):
    """Health segments across the report window, with UTC clock marks every 6 hours."""

    _BAR_H = 7
    _LABEL_H = 10

    def __init__(self, segments: list, start, end, width: float):
        super().__init__()
        self.segments = segments or []
        self.start = start
        self.end = end
        self.width = width
        self.height = self._BAR_H + self._LABEL_H

    def wrap(self, available_width, available_height):
        return self.width, self.height

    def _x(self, value) -> float:
        moment = parse_iso(value)
        span = (self.end - self.start).total_seconds()
        if moment is None or span <= 0:
            return 0.0
        return min(1.0, max(0.0, (moment - self.start).total_seconds() / span)) * self.width

    def draw(self):
        regular, _bold = _font_names()
        canvas = self.canv
        top = self._LABEL_H
        canvas.setFillColor(_c(HEALTH_COLORS["unknown"]))
        canvas.rect(0, top, self.width, self._BAR_H, fill=1, stroke=0)
        for segment in self.segments:
            left = self._x(segment.get("start"))
            right = self._x(segment.get("end"))
            if right <= left:
                continue
            status = segment.get("status") if segment.get("status") in HEALTH_COLORS else "unknown"
            canvas.setFillColor(_c(HEALTH_COLORS[status]))
            canvas.rect(left, top, right - left, self._BAR_H, fill=1, stroke=0)
        canvas.setStrokeColor(_c(GREEN_LINE))
        canvas.setLineWidth(0.5)
        canvas.rect(0, top, self.width, self._BAR_H, fill=0, stroke=1)
        canvas.setFillColor(_c(MUTED))
        canvas.setFont(regular, 6.5)
        for index in range(5):
            moment = self.start + (self.end - self.start) * index / 4
            x = self.width * index / 4
            canvas.line(x, top, x, top - 2)
            label = moment.strftime("%H:%M")
            if index == 0:
                canvas.drawString(x, 1.5, label)
            elif index == 4:
                canvas.drawRightString(x, 1.5, label)
            else:
                canvas.drawCentredString(x, 1.5, label)


def _styles() -> dict:
    regular, bold = _font_names()
    return {
        "section": ParagraphStyle("section", fontName=bold, fontSize=15, leading=19, textColor=_c(GREEN_DARK)),
        "sub": ParagraphStyle("sub", fontName=bold, fontSize=11.5, leading=15, textColor=_c(INK)),
        "minor": ParagraphStyle("minor", fontName=bold, fontSize=9, leading=12, textColor=_c(GREEN_DARK)),
        "body": ParagraphStyle("body", fontName=regular, fontSize=9.5, leading=13, textColor=_c(INK)),
        "muted": ParagraphStyle("muted", fontName=regular, fontSize=8.5, leading=11, textColor=_c(MUTED)),
        "cell": ParagraphStyle("cell", fontName=regular, fontSize=8.5, leading=11, textColor=_c(INK)),
        "cell_small": ParagraphStyle("cell_small", fontName=regular, fontSize=7.5, leading=9.5,
                                     textColor=_c(MUTED)),
        "head": ParagraphStyle("head", fontName=bold, fontSize=8.5, leading=11, textColor=colors.white),
        "big": ParagraphStyle("big", fontName=bold, fontSize=24, leading=28, alignment=TA_CENTER),
        "label": ParagraphStyle("label", fontName=bold, fontSize=8, leading=10, alignment=TA_CENTER,
                                textColor=_c(INK)),
    }


def _total_cards(report: dict, styles: dict, width: float) -> Table:
    counts = totals(report)
    gap = 8
    card_w = (width - gap * 3) / 4
    cells = []
    for tone in TONES:
        big = ParagraphStyle(f"big_{tone}", parent=styles["big"], textColor=_c(TONE_COLORS[tone]))
        card = Table(
            [[Paragraph(str(counts[tone]), big)], [Paragraph(TONE_LABELS[tone].upper(), styles["label"])]],
            colWidths=[card_w],
        )
        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _c(TONE_BACKGROUNDS[tone])),
            ("BOX", (0, 0), (-1, -1), 0.6, _c(GREEN_LINE)),
            ("LINEABOVE", (0, 0), (-1, 0), 2, _c(TONE_COLORS[tone])),
            ("ROUNDEDCORNERS", [8, 8, 8, 8]),
            ("TOPPADDING", (0, 0), (-1, 0), 10),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
        ]))
        cells.append(card)
    row = []
    widths = []
    for index, card in enumerate(cells):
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


def _zebra(rows: int) -> list:
    return [("BACKGROUND", (0, index), (-1, index), _c(WHITE) if index % 2 else _c(GREEN_PALE))
            for index in range(1, rows)]


def _count_cell(value: int, tone: str, styles: dict) -> Paragraph:
    color = TONE_COLORS[tone] if value else "#b0b6b2"
    if value:
        return Paragraph(f'<font color="{color}"><b>{value}</b></font>', styles["cell"])
    return Paragraph(f'<font color="{color}">{value}</font>', styles["cell"])


def _service_table(report: dict, styles: dict, width: float) -> Table | Paragraph:
    services = report.get("services") or []
    if not services:
        return Paragraph("No checklist steps fell in this window.", styles["body"])
    header = [Paragraph("Service", styles["head"])] + [
        Paragraph(TONE_LABELS[tone], styles["head"]) for tone in TONES
    ] + [Paragraph("Total", styles["head"])]
    rows = [header]
    for item in services:
        counts = item.get("counts") or {}
        zone = str(item.get("timezone") or "")
        name = _text(item.get("service") or item.get("service_name"), 200)
        if zone:
            name += f'<br/><font size="7" color="{MUTED}">{_text(zone, 60)}</font>'
        rows.append(
            [Paragraph(name, styles["cell"])]
            + [_count_cell(int(counts.get(tone) or 0), tone, styles) for tone in TONES]
            + [Paragraph(f"<b>{int(item.get('total') or 0)}</b>", styles["cell"])]
        )
    number_w = 52
    table = Table(rows, colWidths=[width - number_w * 5] + [number_w] * 5, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _c(GREEN)),
        ("LINEBELOW", (0, 0), (-1, 0), 1, _c(GREEN_DARK)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, _c(GREEN_LINE)),
        *_zebra(len(rows)),
    ]))
    return table


def _time_cell(problem: dict, styles: dict) -> Paragraph:
    moment = parse_iso(problem.get("time"))
    if moment is None:
        return Paragraph("—", styles["cell"])
    kind = "done" if problem.get("time_kind") == "actual" else "expected"
    text = f"{fmt_short(moment)}<br/><font size='7' color='{MUTED}'>{kind}"
    local = str(problem.get("local_time") or "")
    if local:
        text += f"<br/>local {_text(local[-5:], 10)}"
    return Paragraph(text + "</font>", styles["cell"])


def _problem_table(report: dict, styles: dict, width: float) -> Table | Paragraph:
    problems = report.get("problems") or []
    if not problems:
        return Paragraph("No checklist problems in this window.", styles["body"])
    header = [Paragraph(label, styles["head"]) for label in ("Status", "Service", "Step", "Time (UTC)", "Result")]
    rows = [header]
    for problem in problems:
        step = _text(problem.get("step"), 300)
        checklist = _text(problem.get("checklist"), 120)
        if checklist:
            step += f'<br/><font size="7" color="{MUTED}">{checklist}</font>'
        rows.append([
            _Pill(str(problem.get("tone") or "")),
            Paragraph(_text(problem.get("service"), 200), styles["cell"]),
            Paragraph(step, styles["cell"]),
            _time_cell(problem, styles),
            Paragraph(_text(problem.get("result")) or "—", styles["cell"]),
        ])
    widths = [62, 98, 140, 74]
    widths.append(width - sum(widths))
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _c(GREEN)),
        ("LINEBELOW", (0, 0), (-1, 0), 1, _c(GREEN_DARK)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, _c(GREEN_LINE)),
        *_zebra(len(rows)),
    ]))
    return table


def _table_style(rows: int) -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _c(GREEN)),
        ("LINEBELOW", (0, 0), (-1, 0), 1, _c(GREEN_DARK)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, _c(GREEN_LINE)),
        *_zebra(rows),
    ])


def _span_cell(item: dict, styles: dict, running: bool = False) -> Paragraph:
    start = parse_iso(item.get("start"))
    end = parse_iso(item.get("end"))
    if start is None:
        return Paragraph("—", styles["cell"])
    until = "still running" if running else (f"to {fmt_short(end)}" if end is not None else "")
    return Paragraph(f"{fmt_short(start)}<br/><font size='7' color='{MUTED}'>{until}</font>", styles["cell"])


def _health_summary(row: dict, styles: dict) -> Paragraph:
    parts = []
    for status, label, key in STATUS_SUMMARY:
        color = HEALTH_COLORS[status] if status != "unknown" else MUTED
        parts.append(f'<font color="{color}"><b>{label}</b></font> {fmt_duration(row.get(key))}')
    return Paragraph("&nbsp;&nbsp;&nbsp;".join(parts), styles["cell"])


def _health_problem_table(row: dict, styles: dict, width: float) -> Table | Paragraph:
    problems = row.get("problems") or []
    if not problems:
        return Paragraph("No health problems in this window.", styles["muted"])
    header = [Paragraph(label, styles["head"]) for label in ("Status", "Check", "Time (UTC)", "Duration", "Message")]
    rows = [header]
    for problem in problems:
        status = problem.get("status") if problem.get("status") in STATUS_LABELS else "unknown"
        rows.append([
            _Pill(status, width=50, label=STATUS_LABELS[status], color=HEALTH_COLORS[status]),
            Paragraph(_text(card_name(problem.get("name") or problem.get("card_key")), 200), styles["cell"]),
            _span_cell(problem, styles),
            Paragraph(fmt_duration(span_seconds(problem)), styles["cell"]),
            Paragraph(_compact(problem.get("message"), 280) or "—", styles["cell"]),
        ])
    widths = [58, 122, 78, 50]
    widths.append(width - sum(widths))
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(_table_style(len(rows)))
    return table


def _action_table(row: dict, styles: dict, width: float) -> Table | Paragraph:
    actions = row.get("actions") or []
    if not actions:
        return Paragraph("No restarts, stops, or starts in this window.", styles["muted"])
    header = [Paragraph(label, styles["head"])
              for label in ("Action", "Status", "Name", "Time (UTC)", "Actor", "Details")]
    rows = [header]
    for action in actions:
        kind = str(action.get("action") or "").strip().lower()
        status = str(action.get("status") or "").strip().lower()
        status_label = ACTION_STATUS_LABELS.get(status, status.capitalize() or "Unknown")
        details = "<br/>".join(
            f"<b>{escape(label)}:</b> {_compact(value, 160 if label == 'Details' else 220)}"
            for label, value in action_details(action)
        )
        duration = fmt_duration(span_seconds(action))
        rows.append([
            Paragraph(f"<b>{escape(ACTION_LABELS.get(kind, kind.capitalize() or 'Action'))}</b>"
                      f"<br/><font size='7' color='{MUTED}'>{duration}</font>", styles["cell"]),
            _Pill(status, width=48, label=status_label, color=ACTION_STATUS_COLORS.get(status, GREEN_SOFT)),
            Paragraph(_text(card_name(action.get("name") or action.get("systemd_name")), 200) or "—", styles["cell"]),
            _span_cell(action, styles, running=status == "running"),
            Paragraph(_text(action.get("actor"), 120) or "unknown", styles["cell"]),
            Paragraph(details or "—", styles["cell"]),
        ])
    widths = [52, 56, 96, 78, 66]
    widths.append(width - sum(widths))
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(_table_style(len(rows)))
    return table


def _health_section(report: dict, styles: dict, width: float) -> list:
    rows = health_rows(report)
    counts = health_counts(report)
    title = [
        Spacer(1, 18),
        Paragraph("Health and actions", styles["section"]),
        HRFlowable(width="100%", thickness=1, color=_c(GREEN_SOFT), spaceBefore=3, spaceAfter=8),
    ]
    start = parse_iso(report.get("window_start"))
    end = parse_iso(report.get("window_end"))
    if not rows or start is None or end is None or end <= start:
        return title + [Paragraph("No health history in this window.", styles["body"])]
    failed = f" ({counts['failed_actions']} failed)" if counts["failed_actions"] else ""
    story = []
    intro = [
        Paragraph(f"Status journal and restarts, stops and starts for the same window. "
                  f"{counts['problems']} health problems, {counts['actions']} actions{failed}.",
                  styles["muted"]),
        Spacer(1, 4),
    ]
    for index, row in enumerate(rows):
        machines = row.get("kind") == "machines"
        problems = row.get("problems") or []
        head = [
            Spacer(1, 10),
            Paragraph(_text(health_heading(row), 200), styles["sub"]),
            Spacer(1, 3),
            _health_summary(row, styles),
            Spacer(1, 4),
            _StatusBar(row.get("segments"), start, end, width),
            Spacer(1, 6),
            Paragraph(f"Problems ({len(problems)})", styles["minor"]),
            Spacer(1, 3),
            _health_problem_table(row, styles, width),
        ]
        if index:
            head.insert(0, HRFlowable(width="100%", thickness=0.5, color=_c(GREEN_LINE), spaceBefore=6))
            story.append(KeepTogether(head))
        else:
            # Keep the section title with the first service, so it is not left alone at the page bottom.
            story.append(KeepTogether(title + intro + head))
        if machines:
            continue
        story.append(KeepTogether([
            Spacer(1, 6),
            Paragraph(f"Actions ({len(row.get('actions') or [])})", styles["minor"]),
            Spacer(1, 3),
            _action_table(row, styles, width),
        ]))
    return story


def render_pdf(report: dict, generated_at=None, sections=None) -> bytes:
    """report is the serviceapi checklist window JSON plus the health-window rows under ``health``.

    sections is a list of SECTIONS ids; None means all of them. Sections left out are not drawn at all.
    """
    styles = _styles()
    window = window_label(report)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN_X,
        rightMargin=_MARGIN_X,
        topMargin=_HEADER_H + 22,
        bottomMargin=_FOOTER_H + 14,
        title="Allgreen daily report",
        author="Allgreen",
        subject=f"Checklists and health, {window}",
    )
    width = doc.width
    chosen = section_set(sections)
    counts = totals(report)
    problems = report.get("problems") or []
    story = [
        Paragraph(f"Window: <b>{escape(window)}</b>", styles["body"]),
        Spacer(1, 10),
    ]
    if "checklists" in chosen:
        story += [
            Paragraph(section_heading("checklists", chosen), styles["section"]),
            HRFlowable(width="100%", thickness=1, color=_c(GREEN_SOFT), spaceBefore=3, spaceAfter=10),
            _total_cards(report, styles, width),
            Spacer(1, 6),
            Paragraph(f"{sum(counts.values())} checklist steps in this window.", styles["muted"]),
            Spacer(1, 14),
        ]
    if "checklist_problems" in chosen:
        story += [
            Paragraph(f"{section_heading('checklist_problems', chosen)} ({len(problems)})", styles["sub"]),
            Spacer(1, 6),
            _problem_table(report, styles, width),
            Spacer(1, 16),
        ]
    if "by_service" in chosen:
        story.append(KeepTogether([
            Paragraph(section_heading("by_service", chosen), styles["sub"]),
            Spacer(1, 6),
            _service_table(report, styles, width),
        ]))
    if "health" in chosen:
        story += _health_section(report, styles, width)
    if generated_at is not None:
        story += [Spacer(1, 14), Paragraph(f"Generated {fmt_stamp(generated_at)} UTC.", styles["muted"])]
    draw = _decorate(window)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return buffer.getvalue()
