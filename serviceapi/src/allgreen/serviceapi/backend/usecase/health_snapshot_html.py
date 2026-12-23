"""Health History snapshot as one self-contained HTML file: inline CSS, SVG and script, no network."""

from html import escape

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
main { max-width: 960px; margin: 0 auto; padding: 22px 28px 120px; }
h2 { margin: 0; color: %(dark)s; font-size: 20px; }
h3 { margin: 22px 0 8px; font-size: 15px; }
.meta { margin: 4px 0 12px; }
.rule { border: 0; border-top: 1px solid %(soft)s; margin: 8px 0 14px; }
.summary { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.card { background: %(white)s; border: 1px solid %(line)s; border-top-width: 3px; border-radius: 8px;
  padding: 10px 8px; text-align: center; }
.card .value { font-size: 22px; font-weight: 700; }
.card .label { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .03em; }
.bar { position: relative; height: 8px; border-radius: 3px; overflow: hidden; background: %(unknown)s; }
.bar span { position: absolute; top: 0; bottom: 0; min-width: 1px; }
.bar .future { right: 0; background: %(future)s; }
.bar .action { background: %(action)s; min-width: 2px; z-index: 1; }
.axis { position: relative; height: 16px; color: %(muted)s; font-size: 11px; margin-top: 3px; }
.axis span { position: absolute; transform: translateX(-50%%); }
.axis span.first { transform: none; }
.axis span.last { transform: translateX(-100%%); }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin: 6px 0 0; padding: 0; list-style: none;
  color: %(muted)s; font-size: 12px; }
.dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%%; margin-right: 5px; }
.toolbar { display: flex; gap: 8px; align-items: center; margin: 22px 0 8px; }
.toolbar h3 { margin: 0; flex: 1; }
button.ctl { background: %(white)s; color: %(dark)s; border: 1px solid %(line)s; border-radius: 6px;
  padding: 4px 10px; font: inherit; font-size: 12px; cursor: pointer; }
button.ctl:hover { background: %(pale)s; }
.problems { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.problem { background: %(white)s; border: 1px solid %(line)s; border-left: 4px solid; border-radius: 8px; }
.problem .head { display: flex; gap: 10px; align-items: flex-start; width: 100%%; padding: 10px 12px;
  background: none; border: 0; font: inherit; color: inherit; text-align: left; cursor: pointer; }
.problem .head:focus-visible { outline: 2px solid %(green)s; outline-offset: -2px; }
.pill { flex: none; color: #fff; border-radius: 999px; padding: 1px 8px; font-size: 10.5px; font-weight: 700;
  text-transform: uppercase; margin-top: 2px; }
.problem .name { flex: 1; font-weight: 700; word-break: break-word; }
.problem .time { flex: none; text-align: right; color: %(muted)s; font-size: 12px; }
.problem .time b { color: %(ink)s; }
.chevron { flex: none; width: 16px; height: 16px; margin-top: 2px; transition: transform .15s; color: %(soft)s; }
.problem.open .chevron { transform: rotate(90deg); }
.problem .message { margin: 0; padding: 0 12px 10px 12px; white-space: pre-wrap; word-break: break-word;
  font: 12.5px/1.45 "DejaVu Sans Mono", Menlo, Consolas, monospace; color: %(ink)s; }
.problem:not(.open) .message { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; color: %(muted)s; }
.action .sub { display: block; font-weight: 400; color: %(muted)s; font-size: 12.5px; margin-top: 2px;
  word-break: break-word; }
.action .state { font-weight: 700; }
.action .body { margin: 0; padding: 0 12px 10px 38px; display: none; grid-template-columns: max-content 1fr;
  gap: 3px 12px; font-size: 12.5px; }
.action.open .body { display: grid; }
.action .body dt { color: %(muted)s; }
.action .body dd { margin: 0; white-space: pre-wrap; word-break: break-word; }
.action .body dd.mono { font: 12px/1.45 "DejaVu Sans Mono", Menlo, Consolas, monospace; }
.note { color: %(muted)s; }
.generated { margin-top: 18px; color: %(muted)s; font-size: 12px; }
.footer { position: fixed; left: 0; right: 0; bottom: 0; height: 46px; pointer-events: none; }
.footer svg { position: absolute; inset: 0; width: 100%%; height: 100%%; }
.footer span { position: absolute; left: 28px; bottom: 8px; color: #fff; font-size: 11px; }
@media (max-width: 640px) { .summary { grid-template-columns: repeat(2, 1fr); } }
@media print {
  .toolbar button { display: none; }
  .problem .message { display: block !important; -webkit-line-clamp: unset !important; color: %(ink)s !important; }
  .action .body { display: grid !important; }
  .footer { position: static; }
}
""" % {
    "wash": GREEN_WASH, "ink": INK, "green": GREEN, "dark": GREEN_DARK, "pale": GREEN_PALE, "soft": GREEN_SOFT,
    "white": WHITE, "line": GREEN_LINE, "muted": MUTED, "unknown": STATUS_COLORS["unknown"],
    "future": FUTURE_COLOR, "action": ACTION_MARK_COLOR,
}

_SCRIPT = """
(function () {
  var cards = Array.prototype.slice.call(document.querySelectorAll('.problem'));
  function setOpen(card, open) {
    card.classList.toggle('open', open);
    var head = card.querySelector('.head');
    if (head) head.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  cards.forEach(function (card) {
    var head = card.querySelector('.head');
    if (head) head.addEventListener('click', function () { setOpen(card, !card.classList.contains('open')); });
  });
  function setAll(open) { cards.forEach(function (card) { setOpen(card, open); }); }
  var expand = document.getElementById('expand-all');
  var collapse = document.getElementById('collapse-all');
  if (expand) expand.addEventListener('click', function () { setAll(true); });
  if (collapse) collapse.addEventListener('click', function () { setAll(false); });
})();
"""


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


def _header(subtitle: str) -> str:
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
        + f'<p class="subtitle">{escape(subtitle)}</p>'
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


def _summary(journal: dict) -> str:
    cards = []
    for status, label, key in SUMMARY:
        cards.append(
            f'<div class="card" style="border-top-color:{STATUS_COLORS[status]}">'
            f'<div class="value" style="color:{STATUS_TEXT_COLORS[status]}">{escape(fmt_duration(journal.get(key)))}'
            f'</div><div class="label">{escape(label)}</div></div>'
        )
    return f'<section class="summary" aria-label="Summary">{"".join(cards)}</section>'


def _bar(journal: dict) -> str:
    spans = [
        f'<span style="left:{part.left:.3f}%;width:{part.width:.3f}%;background:{STATUS_COLORS[part.status]}" '
        f'title="{escape(STATUS_LABELS[part.status])}"></span>'
        for part in bar_parts(journal)
    ]
    future = future_left(journal)
    if future < 100:
        spans.append(f'<span class="future" style="left:{future:.3f}%" title="Not yet"></span>')
    for mark in action_marks(journal):
        spans.append(
            f'<span class="action" style="left:{mark.left:.3f}%;width:{mark.width:.3f}%" '
            f'title="{escape(mark.title)}"></span>'
        )
    ticks = axis_ticks(journal)
    labels = []
    for index, (label, left) in enumerate(ticks):
        css = "first" if index == 0 else "last" if index == len(ticks) - 1 else ""
        labels.append(f'<span class="{css}" style="left:{left:.3f}%">{escape(label)}</span>')
    legend = "".join(
        f'<li><span class="dot" style="background:{STATUS_COLORS[status]}"></span>{escape(STATUS_LABELS[status])}</li>'
        for status in STATUSES
    )
    legend += f'<li><span class="dot" style="background:{ACTION_MARK_COLOR}"></span>Action</li>'
    legend += '<li><span class="dot" style="background:#d9dcda"></span>Not yet</li>'
    return (
        f'<div class="bar" role="img" aria-label="Health for {escape(str(journal.get("day") or ""))}">'
        f'{"".join(spans)}</div><div class="axis" aria-hidden="true">{"".join(labels)}</div>'
        f'<ul class="legend" aria-label="Legend">{legend}</ul>'
    )


_CHEVRON = ('<svg class="chevron" viewBox="0 0 16 16" aria-hidden="true">'
            '<path d="M6 3 L11 8 L6 13" fill="none" stroke="currentColor" stroke-width="2"/></svg>')


_MONO_FIELDS = ("Unit", "Error", "Details")


def _problem_card(row, index: int) -> str:
    message_id = f"problem-message-{index}"
    message = (f'<pre class="message" id="{message_id}">{escape(row.message)}</pre>'
               if row.message.strip() else "")
    return (
        f'<li class="problem" style="border-left-color:{STATUS_COLORS[row.status]}">'
        f'<button type="button" class="head" aria-expanded="false" aria-controls="{message_id}">'
        f'{_CHEVRON}'
        f'<span class="pill" style="background:{STATUS_COLORS[row.status]}">{escape(row.label)}</span>'
        f'<span class="name">{escape(row.name)}</span>'
        f'<span class="time">{escape(row.range)}<br><b>{escape(row.duration)}</b></span>'
        f'</button>{message}</li>'
    )


def _action_card(row, index: int) -> str:
    body_id = f"action-body-{index}"
    values = dict(row.fields)
    sub = " · ".join(part for part in (
        f"by {values.get('By', 'unknown')}",
        values.get("Reason", ""),
    ) if part and part != "—")
    fields = "".join(
        f'<dt>{escape(label)}</dt><dd class="{"mono" if label in _MONO_FIELDS else ""}">{escape(value)}</dd>'
        for label, value in row.fields
    )
    color = ACTION_STATUS_COLORS[row.status]
    return (
        f'<li class="problem action" style="border-left-color:{color}">'
        f'<button type="button" class="head" aria-expanded="false" aria-controls="{body_id}">'
        f'{_CHEVRON}'
        f'<span class="pill" style="background:{GREEN_DARK}">{escape(row.label)}</span>'
        f'<span class="name">{escape(row.name)}<span class="sub">{escape(sub)}</span></span>'
        f'<span class="time">{escape(row.range)}<br><b>{escape(row.duration)}</b><br>'
        f'<span class="state" style="color:{color}">{escape(row.status_label)}</span></span>'
        f'</button><dl class="body" id="{body_id}">{fields}</dl></li>'
    )


def _events(journal: dict) -> str:
    cards = journal_cards(journal)
    toolbar = (
        '<div class="toolbar">'
        + ('<button type="button" class="ctl" id="expand-all">Expand all</button>'
           '<button type="button" class="ctl" id="collapse-all">Collapse all</button>' if cards else "")
        + "</div>"
    )
    if not cards:
        return toolbar + f'<p class="note">{escape(NO_EVENTS)}</p>'
    items = []
    problem_index = 0
    action_index = 0
    for kind, row in cards:
        if kind == "problem":
            items.append(_problem_card(row, problem_index))
            problem_index += 1
        else:
            items.append(_action_card(row, action_index))
            action_index += 1
    return toolbar + f'<ul class="problems">{"".join(items)}</ul>'


def render_html(journal: dict, generated_at: str | None = None) -> bytes:
    """journal is the service_history JSON plus service, category and kind."""
    title = snapshot_title(journal)
    subtitle = snapshot_subtitle(journal)
    generated = f'<p class="generated">Generated {escape(generated_at)}.</p>' if generated_at else ""
    page = (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(TITLE)}: {escape(subtitle)}</title>"
        f"<style>{_CSS}</style></head><body>"
        + _header(subtitle)
        + "<main>"
        + f"<h2>{escape(title)}</h2>"
        + f'<p class="meta">Day <b>{escape(str(journal.get("day") or ""))}</b>, '
          f'timezone <b>{escape(str(journal.get("tz") or ""))}</b></p>'
        + '<hr class="rule">'
        + _summary(journal)
        + "<h3>Day</h3>"
        + _bar(journal)
        + _events(journal)
        + generated
        + "</main>"
        + _footer()
        + f"<script>{_SCRIPT}</script>"
        + "</body></html>\n"
    )
    return page.encode("utf-8")
