"""Shared status-email renderer.

ORIGIN: hk-td-queue-watcher (https://github.com/ryanzhxu/hk-td-queue-watcher),
`status_email.py`. This file is vendored by copy into the other services that
send status email; edit it there only to keep it identical to the original.
The golden fixtures in `tests/fixtures/status_email/` are what make a
divergence between copies visible.

Design: docs/superpowers/specs/2026-11-19-status-email-design.md, direction B.

Two properties this module must keep:

* **Pure.** No I/O, no network, no clock and no date read. `timestamp` arrives
  pre-formatted from the caller. That is what lets the equally pure `alerts.py`
  import it.
* **Email clients, not browsers.** Nested tables for all layout, and every
  critical property inlined as a `style` attribute -- Gmail discards an entire
  `<style>` block on one syntax error, so no colour may live only in a
  stylesheet. `border-radius` degrades to square corners on Outlook/Windows,
  which is accepted. No images, no SVG, no JS: pills, bars and tiles are table
  cells with a `background-color`, and checkboxes are the literal glyph.

Stdlib only. Adding a dependency is a project anti-goal.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

# Three verdicts, three colours, everywhere. Mid-tone, chosen to survive
# Gmail iOS's wholesale dark-mode recolouring (no Gmail client supports
# prefers-color-scheme, so there is no second palette to switch to).
VERDICT_COLOURS: dict[str, str] = {
    "ok": "#15803d",
    "degraded": "#b45309",
    "failed": "#b91c1c",
}

MAX_HEADLINE = 24

# Fleet subject-line grammar — see ~/.claude/standards/notifications.md (canonical).
# Vendored from hk-td-queue-watcher; keep the function identical.
SUBJECT_STATUSES = ("OK", "DEGRADED", "DOWN", "HIT", "MISS")
SUBJECT_TYPES = ("health", "alert", "report")


def make_subject(status, app, kind, headline, metric=None):
    """Canonical fleet subject: `[STATUS] app kind — headline (metric)`. Pure."""
    status = status.upper()
    if status not in SUBJECT_STATUSES:
        raise ValueError(f"status {status!r} not in {SUBJECT_STATUSES}")
    if kind not in SUBJECT_TYPES:
        raise ValueError(f"type {kind!r} not in {SUBJECT_TYPES}")
    if not app or app != app.lower() or not all(c.isalnum() or c == "-" for c in app):
        raise ValueError(f"app slug {app!r} must be lowercase [a-z0-9-]+")
    headline = headline.strip()
    if len(headline) > MAX_HEADLINE:
        headline = headline[:MAX_HEADLINE] + "…"
    subject = f"[{status}] {app} {kind} — {headline}"
    if metric:
        subject += f" ({metric})"
    return subject


# Light tints of each band colour, for the eyebrow, the summary line and the
# emphasised table row.
_BAND_TINTS: dict[str, tuple[str, str, str]] = {
    # verdict: (eyebrow, summary, row tint)
    "ok": ("#a7e3bd", "#c8f0d7", "#f3fbf6"),
    "degraded": ("#f7d9ab", "#fae6c8", "#fff8ef"),
    "failed": ("#f3b3b3", "#f7cdcd", "#fef4f4"),
}

_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif"

_INK = "#1a1a18"
_MUTED = "#6b6b66"
_LABEL = "#8b95a3"
_RULE = "#e4e7eb"
_RULE_SOFT = "#eef0f3"
_PANEL = "#f6f7f9"

_AMBER_INK = "#92400e"
_AMBER_TINT = "#fef4e6"


@dataclass(frozen=True)
class Cta:
    label: str
    url: str
    warning: str | None = None


@dataclass(frozen=True)
class Row:
    cells: tuple[str, ...]
    pill: str | None = None
    emphasis: bool = False


@dataclass(frozen=True)
class Table:
    headers: tuple[str, ...]
    rows: tuple[Row, ...]


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    note: str | None = None


@dataclass(frozen=True)
class StatusEmail:
    service: str
    verdict: str
    headline: str
    summary: str
    timestamp: str
    cta: Cta | None = None
    blockers: tuple[str, ...] = ()
    blockers_note: str | None = None
    tiles: tuple[Tile, ...] = ()
    table: Table | None = None
    steps: tuple[str, ...] = ()
    active_step: int | None = None
    fold: tuple[str, str] | None = None
    footer: str = ""
    # Last fields, so no existing positional caller moves. The defaults are
    # hk-td's; a service with different blockers or its own accent passes them
    # rather than editing its vendored copy of this file.
    blockers_title: str = "GET THESE OPEN FIRST"
    # Per-service accent: a top edge on the card, so the services are
    # distinguishable in an inbox list without breaking the family. It is a
    # field and not a module constant precisely because it is per-service:
    # a constant would make every vendoring repo edit this file's one line,
    # and then every copy's golden fixtures would differ on purpose, which is
    # exactly the drift the fixtures exist to detect.
    accent: str = "#0f766e"


def _esc(text: str) -> str:
    """Escape caller data exactly once, at the point it enters the markup.

    Escaping in the dataclass instead would double-escape anything the
    renderer re-reads, and escaping twice is a defect in its own right.
    """
    return html.escape(text, quote=True)


def render(email: StatusEmail) -> str:
    """Render `email` as a standalone HTML document.

    HTML only -- callers keep their own plain-text bodies, which stay as
    complete as they are today.
    """
    if email.verdict not in VERDICT_COLOURS:
        raise ValueError(
            f"unknown verdict {email.verdict!r}; expected one of "
            f"{', '.join(sorted(VERDICT_COLOURS))}"
        )
    band = VERDICT_COLOURS[email.verdict]
    eyebrow_tint, summary_tint, row_tint = _BAND_TINTS[email.verdict]

    headline = email.headline
    if len(headline) > MAX_HEADLINE:
        # Truncate before escaping, so the limit counts visible characters
        # rather than the length of entity text.
        headline = headline[:MAX_HEADLINE] + "…"

    out: list[str] = [
        "<!DOCTYPE html>",
        # No lang attribute: these bodies are routinely mixed English and
        # Traditional Chinese, and a shared renderer cannot know which one a
        # given service's copy is in. Declaring en would be a lie a screen
        # reader acts on; omitting it leaves the client's own guess intact.
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{_esc(headline)}</title>",
        "</head>",
        '<body style="margin:0;padding:24px;background-color:#f1f2f4">',
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        '<tr><td align="center">',
        '<table role="presentation" width="540" cellpadding="0" cellspacing="0" border="0"'
        f' style="max-width:540px;background-color:#ffffff;border-radius:12px;'
        f'box-shadow:0 2px 8px rgba(26,26,24,.10);overflow:hidden;'
        f'font-family:{_FONT}">',
        # Service accent: the top edge of the card.
        f'<tr><td height="4" style="height:4px;font-size:0;line-height:0;'
        f'background-color:{_esc(email.accent)}">&nbsp;</td></tr>',
        # Band: the verdict colour IS the status.
        f'<tr><td style="background-color:{band};padding:26px 24px">',
        f'<div style="font-size:11px;line-height:1;font-weight:700;letter-spacing:.16em;'
        f'text-transform:uppercase;color:{eyebrow_tint}">'
        # The separator only exists to join the two; a service that has no
        # clock to read passes timestamp="" and must not get a band reading
        # "Service &middot; " with nothing after it.
        f"{_esc(email.service)}"
        + (f" &middot; {_esc(email.timestamp)}" if email.timestamp else "")
        + "</div>",
        '<div style="font-size:30px;line-height:1.15;font-weight:700;color:#ffffff;'
        f'padding-top:12px">{_esc(headline)}</div>',
        f'<div style="font-size:15px;line-height:1.4;color:{summary_tint};'
        f'padding-top:6px">{_esc(email.summary)}</div>',
        "</td></tr>",
    ]

    slots: list[list[str]] = []
    if email.cta is not None:
        slots.append(_cta(email.cta, band))
    if email.blockers:
        slots.append(_blockers(email.blockers, email.blockers_note, email.blockers_title))
    if email.tiles:
        slots.append(_tiles(email.tiles))
    if email.table is not None:
        slots.append(_table(email.table, row_tint, band))
    if email.steps:
        slots.append(_steps(email.steps, email.active_step))
    if email.fold is not None:
        slots.append(_fold(email.fold))

    # No body slot filled means no body cell at all: an omitted slot must not
    # leave an empty element behind.
    if slots:
        out.append('<tr><td style="padding:22px 24px">')
        for i, slot in enumerate(slots):
            if i:
                out.append(_gap(20))
            out += slot
        out.append("</td></tr>")

    if email.footer:
        out.append(
            '<tr><td style="background-color:#fafaf8;border-top:1px solid #ededea;'
            "padding:16px 24px;font-size:11px;line-height:1.6;color:#8a8a84\">"
            f"{_esc(email.footer)}</td></tr>"
        )

    out += ["</table>", "</td></tr>", "</table>", "</body>", "</html>"]
    return "\n".join(out)


def _cta(cta: Cta, band: str) -> list[str]:
    """Full-width table-cell button in the verdict colour, with the reason
    not to click yet directly beneath it."""
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        f'<tr><td align="center" style="background-color:{band};border-radius:7px">',
        f'<a href="{_esc(cta.url)}" style="display:block;padding:16px;font-size:16px;'
        f'line-height:1;font-weight:700;color:#ffffff;text-decoration:none">'
        f"{_esc(cta.label)}</a>",
        "</td></tr>",
        "</table>",
    ]
    if cta.warning:
        out.append(
            '<div style="font-size:12px;line-height:1.5;color:#b45309;text-align:center;'
            f'padding:8px 0 0">{_esc(cta.warning)}</div>'
        )
    return out


def _blockers(blockers: tuple[str, ...], note: str | None, title: str) -> list[str]:
    lines = "<br>\n".join(f"&#9744;&nbsp; {_esc(b)}" for b in blockers)
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
        ' style="background-color:#fffbf5;border:1px solid #fcd9a8;border-radius:10px">',
        '<tr><td style="padding:18px">',
        '<div style="font-size:11px;line-height:1;font-weight:700;letter-spacing:.12em;'
        f'color:{_AMBER_INK};padding-bottom:10px">{_esc(title)}</div>',
        f'<div style="font-size:15px;line-height:1.9;color:{_INK}">',
        lines,
        "</div>",
    ]
    if note:
        out.append(
            '<div style="font-size:13px;line-height:1.55;color:#5a5346;margin-top:11px;'
            'padding-top:11px;border-top:1px solid #f0e4cf">'
            f"{_esc(note)}</div>"
        )
    return out + ["</td></tr>", "</table>"]


def _tiles(tiles: tuple[Tile, ...]) -> list[str]:
    width = 100 // len(tiles)
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        "<tr>",
    ]
    for i, tile in enumerate(tiles):
        # A lone cell gets no side padding at all: the i == 0 branch would
        # give it padding-right on a 100%-wide cell and sit it off-centre.
        pad = "" if len(tiles) == 1 else (
            "padding-right:5px" if i == 0 else (
                "padding-left:5px" if i == len(tiles) - 1 else "padding:0 3px"
            )
        )
        out.append(f'<td width="{width}%" valign="top" style="{pad}">')
        out.append(
            f'<div style="background-color:{_PANEL};border-radius:7px;padding:12px 10px">'
        )
        out.append(
            '<div style="font-size:11px;line-height:1;font-weight:700;letter-spacing:.12em;'
            f'text-transform:uppercase;color:{_LABEL}">{_esc(tile.label)}</div>'
        )
        out.append(
            '<div style="font-size:22px;line-height:1.1;font-weight:700;'
            f'font-variant-numeric:tabular-nums;color:{_INK};padding-top:7px">'
            f"{_esc(tile.value)}</div>"
        )
        if tile.note:
            out.append(
                f'<div style="font-size:12px;line-height:1.35;color:{_MUTED};'
                f'padding-top:4px">{_esc(tile.note)}</div>'
            )
        out += ["</div>", "</td>"]
    return out + ["</tr>", "</table>"]


def _table(table: Table, row_tint: str, band: str) -> list[str]:
    has_pill = any(row.pill for row in table.rows)
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
        f' style="border:1px solid {_RULE};border-radius:8px">',
    ]
    # headers=() is how a caller asks for the mockup's header-less table, so
    # the header row must not open at all -- an empty <tr> renders as a stray
    # gap in some clients and is dropped in others.
    if table.headers:
        out.append(f'<tr style="background-color:{_PANEL}">')
        for header in table.headers:
            out.append(
                f'<td style="padding:10px 16px;border-bottom:1px solid {_RULE};font-size:11px;'
                f'line-height:1;font-weight:700;letter-spacing:.12em;text-transform:uppercase;'
                f'color:{_LABEL}">{_esc(header)}</td>'
            )
        if has_pill:
            out.append(f'<td style="border-bottom:1px solid {_RULE}"></td>')
        out.append("</tr>")

    last = len(table.rows) - 1
    for i, row in enumerate(table.rows):
        # The tint goes on every <td>, not on the <tr>: Outlook's Word engine
        # ignores background-color on a row, and a verdict-derived colour must
        # not sit on an element that cannot hold it.
        tint = f"background-color:{row_tint};" if row.emphasis else ""
        out.append("<tr>")
        border = "" if i == last else f"border-bottom:1px solid {_RULE_SOFT};"
        for j, cell in enumerate(row.cells):
            if j == 0:
                weight = 700 if row.emphasis else 600
                inner = (
                    f'<div style="font-size:15px;line-height:1.2;font-weight:{weight};'
                    f'color:{_INK}">{_esc(cell)}</div>'
                )
            else:
                inner = (
                    f'<div style="font-size:13px;line-height:1.4;color:{_MUTED}">'
                    f"{_esc(cell)}</div>"
                )
            out.append(f'<td style="{tint}{border}padding:14px 16px">{inner}</td>')
        if has_pill:
            pill = ""
            if row.pill:
                pill = (
                    f'<span style="display:inline-block;background-color:{band};'
                    "color:#ffffff;border-radius:5px;font-size:10px;line-height:1;"
                    'font-weight:700;letter-spacing:.06em;padding:6px 9px">'
                    f"{_esc(row.pill)}</span>"
                )
            out.append(f'<td align="right" style="{tint}{border}padding:14px 16px">{pill}</td>')
        out.append("</tr>")
    return out + ["</table>"]


def _steps(steps: tuple[str, ...], active_step: int | None) -> list[str]:
    """Numbered strip, equal cells, the active one tinted amber.

    `active_step` is one-based -- it is the step number shown in the strip, so
    `active_step=1` highlights the cell numbered 1. None highlights nothing.
    """
    width = 100 // len(steps)
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        "<tr>",
    ]
    for i, step in enumerate(steps):
        # Same lone-cell guard as _tiles.
        pad = "" if len(steps) == 1 else (
            "padding-right:5px" if i == 0 else (
                "padding-left:5px" if i == len(steps) - 1 else "padding:0 3px"
            )
        )
        active = i + 1 == active_step
        panel = _AMBER_TINT if active else _PANEL
        numeral = _AMBER_INK if active else "#4a5461"
        label = _AMBER_INK if active else _MUTED
        out += [
            f'<td width="{width}%" valign="top" style="{pad}">',
            f'<div style="background-color:{panel};border-radius:7px;padding:11px 9px;'
            'text-align:center">',
            f'<div style="font-size:15px;line-height:1;font-weight:700;color:{numeral}">'
            f"{i + 1}</div>",
            f'<div style="font-size:11px;line-height:1.35;color:{label};padding-top:5px">'
            f"{_esc(step)}</div>",
            "</div>",
            "</td>",
        ]
    return out + ["</tr>", "</table>"]


def _fold(fold: tuple[str, str]) -> list[str]:
    """Raw log / raw JSON behind a <details>.

    The text goes in escaped but otherwise verbatim: no re-indenting and no
    re-wrapping, so `html.escape(text) in render(...)` holds. Long lines wrap
    visually via white-space:pre-wrap rather than by altering the string.
    """
    label, text = fold
    return [
        '<details style="margin:0">',
        f'<summary style="font-size:11px;line-height:1;font-weight:700;letter-spacing:.12em;'
        f'text-transform:uppercase;color:{_LABEL};cursor:pointer">{_esc(label)}</summary>',
        f'<pre style="margin:10px 0 0;padding:12px;background-color:{_PANEL};'
        f'border:1px solid {_RULE};border-radius:8px;font-family:Menlo,Consolas,monospace;'
        f'font-size:12px;line-height:1.5;color:{_INK};white-space:pre-wrap;'
        f'word-break:break-word">{_esc(text)}</pre>',
        "</details>",
    ]


def _gap(px: int) -> str:
    """Vertical space between slots, as an explicit-height spacer `<div>`
    rather than a margin: Outlook ignores margins on block elements often
    enough not to rely on them. The `&nbsp;` with `font-size:0;line-height:0`
    is what keeps the div from collapsing in clients that drop empty ones."""
    return (
        f'<div style="font-size:0;line-height:0;height:{px}px">&nbsp;</div>'
    )
