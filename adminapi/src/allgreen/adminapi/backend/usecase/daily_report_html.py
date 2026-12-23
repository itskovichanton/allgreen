"""Daily report as one self-contained HTML file: inline CSS, SVG and script, no network. Same content as the PDF."""

from html import escape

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
from src.allgreen.adminapi.backend.usecase.daily_report_pdf import (
    ACTION_STATUS_COLORS,
    GREEN,
    GREEN_DARK,
    GREEN_LINE,
    GREEN_PALE,
    GREEN_SOFT,
    GREEN_WASH,
    HEALTH_COLORS,
    INK,
    MUTED,
    TONE_BACKGROUNDS,
    TONE_COLORS,
    WHITE,
)

TITLE = "Allgreen daily report"

_CHEVRON = (
    '<svg class="chevron" viewBox="0 0 16 16" aria-hidden="true">'
    '<path d="M6 3.5 L11 8 L6 12.5" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)

_CSS = """
* { box-sizing: border-box; }
body { margin: 0; background: %(wash)s; color: %(ink)s;
  font: 14px/1.45 "DejaVu Sans", Arial, "Helvetica Neue", sans-serif; }
.header { position: relative; background: %(green)s; border-bottom: 4px solid %(dark)s; color: #fff;
  padding: 18px 28px 16px 84px; min-height: 78px; overflow: hidden; }
.header .leaf { position: absolute; left: 28px; top: 18px; }
.header h1 { margin: 0; font-size: 22px; line-height: 1.2; }
.header .subtitle { margin: 4px 0 0; color: %(pale)s; font-size: 13px; }
.header .gears { position: absolute; right: 24px; top: 8px; }
main { max-width: 1040px; margin: 0 auto; padding: 22px 28px 120px; }
h2, h3, h4 { margin: 0; }
h2 { color: %(dark)s; font-size: 20px; }
h3 { font-size: 15px; }
h4 { color: %(dark)s; font-size: 12.5px; }
.window { margin: 0 0 12px; }
.toolbar { display: flex; gap: 8px; justify-content: flex-end; margin: 0 0 8px; }
button.ctl { background: %(white)s; color: %(dark)s; border: 1px solid %(line)s; border-radius: 6px;
  padding: 6px 10px; font: inherit; font-size: 12px; cursor: pointer; }
button.ctl:hover { background: %(pale)s; }
details.block, details.health, details.sub { margin: 14px 0 0; }
details.block { border-top: 1px solid %(soft)s; padding-top: 8px; }
details > summary { display: flex; align-items: center; gap: 8px; cursor: pointer; list-style: none; }
details > summary::-webkit-details-marker { display: none; }
details > summary h2, details > summary h3, details > summary h4 { flex: 1; }
.chevron { flex: none; width: 16px; height: 16px; color: %(soft)s; transition: transform .15s; }
details[open] > summary .chevron { transform: rotate(90deg); }
.fold { padding: 10px 0 4px; }
.rule { border: 0; border-top: 1px solid %(soft)s; margin: 6px 0 14px; }
.totals { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.card { border: 1px solid %(line)s; border-top-width: 3px; border-radius: 8px; padding: 12px 8px; text-align: center; }
.card .value { font-size: 28px; font-weight: 700; line-height: 1.15; }
.card .label { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .03em; }
.note { color: %(muted)s; font-size: 12.5px; margin: 6px 0 0; }
.scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 8px 0 0;
  border: 1px solid %(line)s; border-radius: 8px; background: %(white)s; }
table { width: max-content; min-width: 100%%; border-collapse: collapse; background: %(white)s; font-size: 12.5px; }
th { background: %(green)s; color: #fff; text-align: left; font-weight: 700; padding: 6px 8px;
  border-bottom: 1px solid %(dark)s; white-space: nowrap; }
td { padding: 6px 8px; vertical-align: top; border-bottom: 1px solid %(line)s; }
tbody tr:nth-child(odd) td { background: %(pale)s; }
td.num, th.num { width: 64px; white-space: nowrap; }
td.when, td.who { white-space: nowrap; }
td.step { min-width: 160px; }
.zero { color: #b0b6b2; }
.small { display: block; color: %(muted)s; font-size: 11px; }
.text { white-space: pre-wrap; overflow-wrap: break-word; }
.mono { font: 12px/1.45 "DejaVu Sans Mono", Menlo, Consolas, monospace; white-space: pre-wrap;
  overflow-wrap: break-word; }
.clip { max-height: 9.5rem; overflow: auto; min-width: 220px; max-width: 420px; white-space: pre-wrap; }
.pill { display: inline-block; color: #fff; border-radius: 999px; padding: 1px 8px; font-size: 10.5px;
  font-weight: 700; text-transform: uppercase; white-space: nowrap; }
.durations { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12.5px; margin: 2px 0 6px; }
.bar { position: relative; height: 8px; overflow: hidden; background: %(unknown)s; border: 1px solid %(line)s; }
.bar span { position: absolute; top: 0; bottom: 0; min-width: 1px; }
.axis { position: relative; height: 16px; color: %(muted)s; font-size: 11px; margin-top: 2px; }
.axis span { position: absolute; transform: translateX(-50%%); }
.axis span.first { transform: none; }
.axis span.last { transform: translateX(-100%%); }
.cards { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.problem { background: %(white)s; border: 1px solid %(line)s; border-left: 4px solid; border-radius: 8px; }
.problem .head { display: flex; gap: 10px; align-items: flex-start; width: 100%%; padding: 10px 12px;
  background: none; border: 0; font: inherit; color: inherit; text-align: left; cursor: pointer; }
.problem .head:focus-visible, details > summary:focus-visible { outline: 2px solid %(green)s; outline-offset: -2px; }
.problem .name { flex: 1; font-weight: 700; overflow-wrap: break-word; }
.problem .time { flex: none; text-align: right; color: %(muted)s; font-size: 12px; }
.problem .time b { color: %(ink)s; }
.problem.open .chevron { transform: rotate(90deg); }
.problem .message, .problem .body { margin: 0; padding: 0 12px 10px 38px; }
.problem .message { max-height: 14rem; overflow: auto; white-space: pre-wrap; overflow-wrap: break-word;
  font: 12.5px/1.45 "DejaVu Sans Mono", Menlo, Consolas, monospace; color: %(ink)s; }
.problem.open .message { white-space: pre; overflow-wrap: normal; }
.problem:not(.open) .message { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; max-height: none; color: %(muted)s; }
.problem .body { display: none; }
.problem.open .body { display: block; }
.problem .body dl { margin: 0; display: grid; grid-template-columns: max-content 1fr; gap: 3px 12px; font-size: 12.5px; }
.problem .body dt { font-weight: 700; }
.problem .body dd { margin: 0; white-space: pre-wrap; overflow-wrap: break-word; }
.health .fold { padding-top: 8px; }
.generated { margin-top: 18px; color: %(muted)s; font-size: 12px; }
.footer { position: fixed; left: 0; right: 0; bottom: 0; height: 46px; pointer-events: none; }
.footer svg { position: absolute; inset: 0; width: 100%%; height: 100%%; }
.footer span { position: absolute; left: 28px; bottom: 8px; color: #fff; font-size: 11px; }
@media (max-width: 720px) {
  .header { padding: 14px 16px 12px 64px; min-height: 68px; }
  .header .leaf { left: 16px; top: 14px; }
  .header .gears { display: none; }
  .header h1 { font-size: 18px; }
  main { padding: 16px 12px 100px; }
  .totals { grid-template-columns: repeat(2, 1fr); }
  .problem .head { flex-wrap: wrap; }
  .problem .time { width: 100%%; text-align: left; padding-left: 26px; }
  .clip { min-width: 180px; max-width: 280px; }
}
@media print {
  body { background: %(white)s; }
  .header, th, .pill, .card, .bar span, tbody tr:nth-child(odd) td {
    -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  main { max-width: none; padding-bottom: 24px; }
  .toolbar, .chevron { display: none; }
  details > *:not(summary) { display: block !important; }
  .problem .message { display: block !important; -webkit-line-clamp: unset !important; color: %(ink)s !important; }
  .problem .body { display: block !important; }
  .clip, .problem .message, .scroll { max-height: none; overflow: visible; }
  thead { display: table-header-group; }
  tr { break-inside: avoid; }
  .footer { position: static; }
}
""" % {
    "wash": GREEN_WASH, "ink": INK, "green": GREEN, "dark": GREEN_DARK, "pale": GREEN_PALE, "soft": GREEN_SOFT,
    "white": WHITE, "line": GREEN_LINE, "muted": MUTED, "unknown": HEALTH_COLORS["unknown"],
}

_SCRIPT = """
(function () {
  var folds = Array.prototype.slice.call(document.querySelectorAll('details.block, details.health, details.sub'));
  var cards = Array.prototype.slice.call(document.querySelectorAll('.problem'));
  function setCard(card, open) {
    card.classList.toggle('open', open);
    var head = card.querySelector('.head');
    if (head) head.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  cards.forEach(function (card) {
    var head = card.querySelector('.head');
    if (head) head.addEventListener('click', function () { setCard(card, !card.classList.contains('open')); });
  });
  function setAll(open) {
    folds.forEach(function (fold) { fold.open = open; });
    cards.forEach(function (card) { setCard(card, open); });
  }
  var expand = document.getElementById('expand-all');
  var collapse = document.getElementById('collapse-all');
  if (expand) expand.addEventListener('click', function () { setAll(true); });
  if (collapse) collapse.addEventListener('click', function () { setAll(false); });
})();
"""


def _t(value) -> str:
    return escape(str(value or "").strip())


def _leaf_svg(size: int, fill: str, vein: str, css_class: str = "") -> str:
    return (
        f'<svg class="{css_class}" width="{size}" height="{size}" viewBox="0 0 30 30" aria-hidden="true">'
        f'<path d="M2 28 C1 6 10 2 28 2 C28 20 22 29 2 28 Z" fill="{fill}"/>'
        f'<path d="M4 26 L25 5" stroke="{vein}" stroke-width="1.2"/></svg>'
    )


def _gear_svg(cx: float, cy: float, radius: float, fill: str, hole: str, teeth: int = 8) -> str:
    parts = []
    for index in range(teeth):
        angle = index * 360.0 / teeth
        parts.append(
            f'<rect x="{cx - radius * 0.17:.2f}" y="{cy - radius * 1.12:.2f}" width="{radius * 0.34:.2f}" '
            f'height="{radius * 0.42:.2f}" fill="{fill}" transform="rotate({angle:.1f} {cx} {cy})"/>'
        )
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{radius * 0.82:.2f}" fill="{fill}"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{radius * 0.34:.2f}" fill="{hole}"/>')
    return "".join(parts)


def _header(window: str) -> str:
    gears = (
        '<svg class="gears" width="110" height="64" viewBox="0 0 110 64" aria-hidden="true">'
        + _gear_svg(84, 26, 20, GREEN_DARK, GREEN)
        + _gear_svg(54, 44, 11, GREEN_SOFT, GREEN)
        + '<g transform="translate(4 14)"><path d="M1 15 C0 3 5 1 15 1 C15 10 12 15 1 15 Z" '
        + f'fill="{GREEN_PALE}"/><path d="M2 14 L13 3" stroke="{GREEN_SOFT}" stroke-width="1"/></g></svg>'
    )
    return (
        '<header class="header">'
        + _leaf_svg(40, GREEN_SOFT, GREEN_DARK, "leaf")
        + f"<h1>{escape(TITLE)}</h1>"
        + f'<p class="subtitle">{escape(window)}</p>'
        + gears
        + "</header>"
    )


def _footer() -> str:
    return (
        '<footer class="footer"><svg viewBox="0 0 1000 46" preserveAspectRatio="none" aria-hidden="true">'
        f'<path d="M0 46 L0 18 C200 11 350 25 550 18 C750 11 900 21 1000 15 L1000 46 Z" fill="{GREEN_SOFT}"/>'
        f'<path d="M0 46 L0 28 C200 34 350 22 550 28 C750 34 900 25 1000 26 L1000 46 Z" fill="{GREEN}"/>'
        "</svg><span>Allgreen</span></footer>"
    )


def _pill(label: str, color: str) -> str:
    return f'<span class="pill" style="background:{color}">{escape(label)}</span>'


def _fold(css: str, heading: str, body: str, opened: bool = True) -> str:
    opened_attr = " open" if opened else ""
    return (
        f'<details class="{css}"{opened_attr}><summary>{_CHEVRON}{heading}</summary>'
        f'<div class="fold">{body}</div></details>'
    )


def _table(markup: str) -> str:
    return f'<div class="scroll">{markup}</div>'


def _checklists(report: dict, chosen: set) -> str:
    counts = totals(report)
    cards = "".join(
        f'<div class="card" style="background:{TONE_BACKGROUNDS[tone]};border-top-color:{TONE_COLORS[tone]}">'
        f'<div class="value" style="color:{TONE_COLORS[tone]}">{counts[tone]}</div>'
        f'<div class="label">{escape(TONE_LABELS[tone])}</div></div>'
        for tone in TONES
    )
    body = (
        f'<div class="totals" aria-label="Checklist totals">{cards}</div>'
        f'<p class="note">{sum(counts.values())} checklist steps in this window.</p>'
    )
    return (
        f'<section id="checklists">'
        + _fold("block", f'<h2>{escape(section_heading("checklists", chosen))}</h2>', body)
        + "</section>"
    )


def _time_cell(problem: dict) -> str:
    moment = parse_iso(problem.get("time"))
    if moment is None:
        return "—"
    kind = "done" if problem.get("time_kind") == "actual" else "expected"
    local = str(problem.get("local_time") or "")
    extra = f"<br>local {escape(local[-5:])}" if local else ""
    return f'{escape(fmt_short(moment))}<span class="small">{kind}{extra}</span>'


def _checklist_problems(report: dict, chosen: set) -> str:
    problems = report.get("problems") or []
    title = f'<h3>{escape(section_heading("checklist_problems", chosen))} ({len(problems)})</h3>'
    if not problems:
        body = "<p>No checklist problems in this window.</p>"
    else:
        rows = []
        for problem in problems:
            tone = problem.get("tone") if problem.get("tone") in TONE_COLORS else "waiting"
            checklist = _t(problem.get("checklist"))
            step = _t(problem.get("step")) + (f'<span class="small">{checklist}</span>' if checklist else "")
            result = _t(problem.get("result")) or "—"
            rows.append(
                f"<tr><td>{_pill(TONE_LABELS[tone], TONE_COLORS[tone])}</td>"
                f"<td class=\"who\">{_t(problem.get('service'))}</td><td class=\"step\">{step}</td>"
                f"<td class=\"when\">{_time_cell(problem)}</td>"
                f'<td class="text"><div class="clip">{result}</div></td></tr>'
            )
        body = _table(
            "<table><thead><tr><th>Status</th><th>Service</th><th>Step</th>"
            f'<th>Time (UTC)</th><th>Result</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
        )
    return f'<section id="checklist-problems">{_fold("sub", title, body)}</section>'


def _count_cell(value: int, tone: str) -> str:
    if value:
        return f'<td class="num"><b style="color:{TONE_COLORS[tone]}">{value}</b></td>'
    return f'<td class="num"><span class="zero">{value}</span></td>'


def _by_service(report: dict, chosen: set) -> str:
    services = report.get("services") or []
    title = f'<h3>{escape(section_heading("by_service", chosen))}</h3>'
    if not services:
        body = "<p>No checklist steps fell in this window.</p>"
    else:
        rows = []
        for item in services:
            counts = item.get("counts") or {}
            zone = _t(item.get("timezone"))
            name = _t(item.get("service") or item.get("service_name")) + (
                f'<span class="small">{zone}</span>' if zone else "")
            rows.append(
                f"<tr><td class=\"who\">{name}</td>"
                + "".join(_count_cell(int(counts.get(tone) or 0), tone) for tone in TONES)
                + f'<td class="num"><b>{int(item.get("total") or 0)}</b></td></tr>'
            )
        head = "".join(f'<th class="num">{escape(TONE_LABELS[tone])}</th>' for tone in TONES)
        body = _table(
            f'<table><thead><tr><th>Service</th>{head}<th class="num">Total</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>'
        )
    return f'<section id="by-service">{_fold("sub", title, body)}</section>'


def _percent(value, start, end) -> float:
    moment = parse_iso(value)
    span = (end - start).total_seconds()
    if moment is None or span <= 0:
        return 0.0
    return min(1.0, max(0.0, (moment - start).total_seconds() / span)) * 100


def _status_bar(segments: list, start, end, heading: str) -> str:
    spans = []
    for segment in segments or []:
        left = _percent(segment.get("start"), start, end)
        right = _percent(segment.get("end"), start, end)
        if right <= left:
            continue
        status = segment.get("status") if segment.get("status") in HEALTH_COLORS else "unknown"
        spans.append(f'<span style="left:{left:.3f}%;width:{right - left:.3f}%;background:{HEALTH_COLORS[status]}" '
                     f'title="{escape(STATUS_LABELS[status])}"></span>')
    labels = []
    for index in range(5):
        moment = start + (end - start) * index / 4
        css = "first" if index == 0 else "last" if index == 4 else ""
        labels.append(f'<span class="{css}" style="left:{index * 25}%">{moment.strftime("%H:%M")}</span>')
    return (
        f'<div class="bar" role="img" aria-label="Health for {escape(heading)}">{"".join(spans)}</div>'
        f'<div class="axis" aria-hidden="true">{"".join(labels)}</div>'
    )


def _durations(row: dict) -> str:
    parts = []
    for status, label, key in STATUS_SUMMARY:
        color = HEALTH_COLORS[status] if status != "unknown" else MUTED
        parts.append(f'<span><b style="color:{color}">{escape(label)}</b> {escape(fmt_duration(row.get(key)))}</span>')
    return f'<div class="durations">{"".join(parts)}</div>'


def _span_label(item: dict, running: bool = False) -> str:
    start = parse_iso(item.get("start"))
    end = parse_iso(item.get("end"))
    if start is None:
        return "—"
    until = "still running" if running else (f"to {fmt_short(end)}" if end is not None else "")
    return f"{fmt_short(start)}" + (f" {until}" if until else "")


def _health_problems(row: dict, prefix: str) -> str:
    problems = row.get("problems") or []
    title = f"<h4>Problems ({len(problems)})</h4>"
    if not problems:
        body = '<p class="note">No health problems in this window.</p>'
    else:
        items = []
        for index, problem in enumerate(problems):
            status = problem.get("status") if problem.get("status") in STATUS_LABELS else "unknown"
            color = HEALTH_COLORS[status]
            name = _t(card_name(problem.get("name") or problem.get("card_key"))) or "Check"
            message = _t(problem.get("message")) or "—"
            body_id = f"{prefix}-problem-{index}"
            items.append(
                f'<li class="problem" style="border-left-color:{color}">'
                f'<button type="button" class="head" aria-expanded="false" aria-controls="{body_id}">'
                f"{_CHEVRON}{_pill(STATUS_LABELS[status], color)}"
                f'<span class="name">{name}</span>'
                f'<span class="time">{escape(_span_label(problem))}<br>'
                f"<b>{escape(fmt_duration(span_seconds(problem)))}</b></span></button>"
                f'<pre class="message" id="{body_id}">{message}</pre></li>'
            )
        body = f'<ul class="cards">{"".join(items)}</ul>'
    return _fold("sub", title, body)


def _actions(row: dict, prefix: str) -> str:
    actions = row.get("actions") or []
    title = f"<h4>Actions ({len(actions)})</h4>"
    if not actions:
        body = '<p class="note">No restarts, stops, or starts in this window.</p>'
    else:
        items = []
        for index, action in enumerate(actions):
            kind = str(action.get("action") or "").strip().lower()
            status = str(action.get("status") or "").strip().lower()
            status_label = ACTION_STATUS_LABELS.get(status, status.capitalize() or "Unknown")
            color = ACTION_STATUS_COLORS.get(status, GREEN_SOFT)
            details = "".join(
                f'<dt>{escape(label)}</dt><dd class="{"mono" if label in ("Error", "Details") else "text"}">'
                f"{escape(value)}</dd>"
                for label, value in action_details(action)
            )
            body_id = f"{prefix}-action-{index}"
            name = _t(card_name(action.get("name") or action.get("systemd_name"))) or "Action"
            items.append(
                f'<li class="problem action" style="border-left-color:{color}">'
                f'<button type="button" class="head" aria-expanded="false" aria-controls="{body_id}">'
                f"{_CHEVRON}{_pill(status_label, color)}"
                f'<span class="name">{escape(ACTION_LABELS.get(kind, kind.capitalize() or "Action"))}'
                f'<span class="small">{name}</span></span>'
                f'<span class="time">{escape(_span_label(action, running=status == "running"))}<br>'
                f"<b>{escape(fmt_duration(span_seconds(action)))}</b><br>"
                f'{_t(action.get("actor")) or "unknown"}</span></button>'
                f'<div class="body" id="{body_id}">'
                f'{f"<dl>{details}</dl>" if details else "<p class=note>No details.</p>"}'
                f"</div></li>"
            )
        body = f'<ul class="cards">{"".join(items)}</ul>'
    return _fold("sub", title, body)


def _health(report: dict, chosen: set) -> str:
    rows = health_rows(report)
    counts = health_counts(report)
    start = parse_iso(report.get("window_start"))
    end = parse_iso(report.get("window_end"))
    heading = f'<h2>{escape(section_heading("health", chosen))}</h2>'
    if not rows or start is None or end is None or end <= start:
        return (
            '<section id="health">'
            + _fold("block", heading, "<p>No health history in this window.</p>")
            + "</section>"
        )
    failed = f" ({counts['failed_actions']} failed)" if counts["failed_actions"] else ""
    parts = [
        f'<p class="note">Status journal and restarts, stops and starts for the same window. '
        f"{counts['problems']} health problems, {counts['actions']} actions{failed}.</p>"
    ]
    for index, row in enumerate(rows):
        title = health_heading(row)
        body = (
            _durations(row)
            + _status_bar(row.get("segments"), start, end, title)
            + _health_problems(row, f"h{index}")
            + ("" if row.get("kind") == "machines" else _actions(row, f"h{index}"))
        )
        parts.append(_fold("health", f"<h3>{escape(title)}</h3>", body))
    return '<section id="health">' + _fold("block", heading, "".join(parts)) + "</section>"


def render_html(report: dict, generated_at=None, sections=None) -> bytes:
    """Same input and sections as render_pdf."""
    chosen = section_set(sections)
    window = window_label(report)
    body = [
        f'<p class="window">Window: <b>{escape(window)}</b></p>',
        '<div class="toolbar">'
        '<button type="button" class="ctl" id="expand-all">Expand all</button>'
        '<button type="button" class="ctl" id="collapse-all">Collapse all</button>'
        "</div>",
    ]
    if "checklists" in chosen:
        body.append(_checklists(report, chosen))
    if "checklist_problems" in chosen:
        body.append(_checklist_problems(report, chosen))
    if "by_service" in chosen:
        body.append(_by_service(report, chosen))
    if "health" in chosen:
        body.append(_health(report, chosen))
    if generated_at is not None:
        body.append(f'<p class="generated">Generated {escape(fmt_stamp(generated_at))} UTC.</p>')
    page = (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(TITLE)}: {escape(window)}</title>"
        f"<style>{_CSS}</style></head><body>"
        + _header(window)
        + "<main>"
        + "".join(body)
        + "</main>"
        + _footer()
        + f"<script>{_SCRIPT}</script>"
        + "</body></html>\n"
    )
    return page.encode("utf-8")
