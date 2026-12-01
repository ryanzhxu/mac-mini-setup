"""Monitoring / health-check email renderer — the signal-banner chassis.

ORIGIN: hk-td-queue-watcher, `monitor_email.py`. Vendored by copy into the
other services that report their own health. Edit it here only, so the copies
stay identical; `tests/fixtures/monitor_email/` is what makes a divergence
visible instead of silent.

Scope: this renders "is the thing alive and well". It does NOT render an app's
business email -- a found listing, a fare, an opened slot. Those belong to the
app and are themed to its purpose. Spec:
`mac-mini-setup/MONITORING-EMAIL-CHASSIS.md`.

Two properties this module must keep, both inherited from `status_email.py`:

* **Pure.** No I/O, no network, no clock. `timestamp` arrives pre-formatted.
* **Email clients, not browsers.** Tables for layout, every critical property
  inlined. Gmail discards an entire `<style>` block on one CSS syntax error
  (Google's own CSS docs), so the single block here holds nothing but the
  mobile media query and nothing load-bearing depends on it.

Four things this renderer does differently from `status_email.py`, each from a
sourced defect in that file:

1. **The service table is a real data table** -- no `role="presentation"`.
   Email on Acid: a table showing data must keep its semantics or a screen
   reader reads the markup instead of the content. Only layout scaffolding
   gets `role="presentation"` here.
2. **No `font-variant-numeric`.** caniemail does not track `font-variant` in
   any form, so `tabular-nums` was never aligning anything. Numeric columns
   use a monospace stack instead, which is also what the text/plain part needs.
3. **No `<details>`.** Gmail replaces `<details>`/`<summary>` with `<u></u>`,
   leaving an underlined, dead label above permanently-expanded content.
4. **600px**, the only container width any primary source supports.

Plus one upgrade: `color-scheme: light only`, honoured by Gmail's iOS and
Android apps since 2026-09-21 (Email Markup Consortium), so the coloured
banner is no longer repainted by forced dark mode. Google accounts only.

Stdlib only. Adding a dependency is a project anti-goal.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field

# Five states. Colour is never the only cue: each carries a glyph and a word,
# so the verdict survives greyscale, colour blindness and a client that drops
# background colours (WCAG 1.4.1, Level A).
#
# BLOCKED exists because "the site returned 403" and "the machine is low on
# RAM" are different problems. A blocked run is not a failure of the app -- it
# is a failure to observe -- and must not count toward consecutive_failures.
STATES: dict[str, tuple[str, str, str]] = {
    # state:      (banner colour, glyph, word)
    "ok":        ("#15803d", "&#10003;", "OK"),
    "routine":   ("#3f4e63", "&ndash;",  "ROUTINE"),
    "blocked":   ("#6b4ea8", "&#8856;",  "BLOCKED"),
    "degraded":  ("#a4560a", "!",        "DEGRADED"),
    "down":      ("#a41414", "&#10005;", "DOWN"),
}

# Row-level accents. Deliberately not the banner palette: a row says how one
# thing is doing, the banner says how the whole report is doing.
ROW_STATES: dict[str, str] = {
    "ok":   "#116b36",
    "warn": "#9a4a07",
    "bad":  "#a4161a",
    "none": "#4b5563",   # never evaluated. Never a pass.
    "idle": "#6b7482",
}

MAX_HEADLINE = 58

_SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif"
_MONO = "ui-monospace,Menlo,Consolas,'Roboto Mono',monospace"

_INK = "#111827"
_INK2 = "#374151"
_INK3 = "#566072"
_LINK = "#1549b8"
_HAIR = "#e1e5ea"
_HAIR_SOFT = "#eef1f4"
_SUNKEN = "#f4f6f8"
_PAGE = "#e9ecef"
_FOOT = "#fafbfc"


@dataclass(frozen=True)
class Service:
    """One service, job or dependency. The atom of the body."""
    name: str
    detail: str = ""
    tail: str = ""
    state: str = "ok"


@dataclass(frozen=True)
class Group:
    label: str
    rows: tuple[Service, ...]


@dataclass(frozen=True)
class Meter:
    """A resource bar. Health-check email only -- a status report must not
    carry a metric with no business meaning."""
    label: str
    value: str
    percent: int
    state: str = "ok"


@dataclass(frozen=True)
class Hero:
    """The single thing to do, lifted onto the banner with its own button."""
    title: str
    detail: str = ""
    value: str = ""
    button_label: str = ""
    button_url: str = ""


@dataclass(frozen=True)
class MonitorEmail:
    app: str
    state: str
    headline: str
    summary: str
    timestamp: str = ""
    hero: Hero | None = None
    scope_label: str = "WATCHING"
    scope: tuple[str, ...] = ()
    groups: tuple[Group, ...] = ()
    meters: tuple[Meter, ...] = ()
    note: str = ""
    footer: str = ""


def _esc(text: str) -> str:
    """Escape caller data exactly once, where it enters the markup."""
    return html.escape(text, quote=True)


def _safe_url(url: str) -> str:
    """Scheme-checked, not escaped. An href is a URL context, where escaping
    does not neutralise `javascript:`."""
    return _esc(url) if url.startswith(("https://", "http://")) else ""


def subject(email: MonitorEmail) -> str:
    """State word first, then app, then the headline.

    Front-loaded so the verdict reads in the Gmail list without opening, and
    kept short -- Postmark's guidance is ~50 characters.
    """
    word = STATES[email.state][2]
    return f"[{word}] {email.app} — {email.headline}"


def text(email: MonitorEmail) -> str:
    """The text/plain alternative, kept complete rather than a teaser.

    No source I have says this affects deliverability; it is an accessibility
    and fallback requirement, and the HTML must never be more complete.
    """
    word = STATES[email.state][2]
    out = [f"{word}: {email.headline}", ""]
    if email.summary:
        out += [email.summary, ""]
    stamp = f"{email.app} · {email.timestamp}" if email.timestamp else email.app
    out += [stamp, ""]
    if email.scope:
        out.append(f"{email.scope_label}:")
        out += [f"  - {s}" for s in email.scope]
        out.append("")
    if email.hero:
        out.append(f"ACTION: {email.hero.title}")
        if email.hero.detail:
            out.append(f"  {email.hero.detail}")
        if email.hero.value:
            out.append(f"  {email.hero.value}")
        if email.hero.button_url:
            out.append(f"  {email.hero.button_url}")
        out.append("")
    for meter in email.meters:
        out.append(f"{meter.label}: {meter.value} ({meter.percent}%)")
    if email.meters:
        out.append("")
    for group in email.groups:
        out.append(f"{group.label}:")
        for row in group.rows:
            bits = [row.name]
            if row.detail:
                bits.append(row.detail)
            if row.tail:
                bits.append(row.tail)
            out.append("  - " + " — ".join(bits))
        out.append("")
    if email.note:
        out += [email.note, ""]
    if email.footer:
        out.append(email.footer)
    return "\n".join(out).rstrip() + "\n"


def render(email: MonitorEmail) -> str:
    """Render `email` as a standalone HTML document."""
    if email.state not in STATES:
        raise ValueError(
            f"unknown state {email.state!r}; expected one of "
            f"{', '.join(sorted(STATES))}"
        )
    for meter in email.meters:
        if not 0 <= meter.percent <= 100:
            raise ValueError(f"meter percent out of range: {meter.percent}")

    band, glyph, word = STATES[email.state]
    headline = email.headline
    if len(headline) > MAX_HEADLINE:
        # Truncate before escaping, so the limit counts visible characters.
        headline = headline[:MAX_HEADLINE] + "…"

    out: list[str] = [
        "<!DOCTYPE html>",
        # No lang: these bodies mix English and Traditional Chinese and a
        # shared renderer cannot know which. Declaring en would be a lie a
        # screen reader acts on.
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        # Opt out of Gmail's forced recolouring rather than designing mid-tones
        # to survive it. Honoured by the Gmail apps since 2026-09-21.
        '<meta name="color-scheme" content="light only">',
        '<meta name="supported-color-schemes" content="light only">',
        f"<title>{_esc(headline)}</title>",
        # The only <style> block. Nothing load-bearing lives here: one CSS
        # syntax error and Gmail drops the whole block, so everything that
        # must render is inlined above it.
        "<style>",
        "@media screen and (max-width:620px){",
        ".wrap{width:100% !important}",
        ".px{padding-left:18px !important;padding-right:18px !important}",
        ".stack{display:block !important;width:100% !important}",
        ".tailcell{text-align:left !important;padding-top:6px !important}",
        ".h1{font-size:21px !important;line-height:126% !important}",
        ".btn{display:block !important;text-align:center !important}",
        "}",
        "</style>",
        "</head>",
        f'<body style="margin:0;padding:0;background-color:{_PAGE}">',
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"'
        f' border="0" bgcolor="{_PAGE}"'
        f' style="background-color:{_PAGE}">',
        '<tr><td align="center" style="padding:20px 10px">',
        '<table role="presentation" class="wrap" width="600" cellpadding="0"'
        ' cellspacing="0" border="0"'
        f' style="width:600px;max-width:600px;background-color:#ffffff;'
        f'border-radius:10px;overflow:hidden;font-family:{_SANS}">',
    ]

    out += _banner(email, band, glyph, word, headline)
    if email.scope:
        out += _scope(email)
    body = _body(email)
    if body:
        out += body
    if email.footer:
        out += _footer(email.footer)

    out += ["</table>", "</td></tr>", "</table>", "</body>", "</html>"]
    return "\n".join(out)


def _banner(email: MonitorEmail, band: str, glyph: str, word: str,
            headline: str) -> list[str]:
    """Colour + glyph + word, then the answer. No text opacity: it is
    unreliable in email and was failing contrast at 0.8 on these colours, so
    hierarchy comes from size and weight instead."""
    stamp = f"{_esc(email.app)}"
    if email.timestamp:
        stamp += f" &middot; {_esc(email.timestamp)}"
    out = [
        f'<tr><td class="px" bgcolor="{band}"'
        f' style="background-color:{band};padding:24px 28px">',
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        "<tr><td>",
        # Status pill. Glyph and word together, so colour is never alone.
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"'
        ' style="display:inline-block;vertical-align:middle">',
        '<tr><td style="border:1px solid #ffffff;border-radius:4px;'
        'padding:4px 9px;font-size:10px;line-height:1;font-weight:700;'
        'letter-spacing:.1em;color:#ffffff">'
        f"{glyph}&nbsp;&nbsp;{word}</td></tr>",
        "</table>",
        '<span style="display:inline-block;vertical-align:middle;'
        'padding-left:10px;font-size:11px;line-height:1.3;font-weight:700;'
        f'letter-spacing:.08em;color:#ffffff">{stamp}</span>',
        "</td></tr>",
        f'<tr><td class="h1" style="padding-top:14px;font-size:26px;'
        f'line-height:1.2;font-weight:700;color:#ffffff">{_esc(headline)}</td></tr>',
    ]
    if email.summary:
        out.append(
            '<tr><td style="padding-top:8px;font-size:14.5px;line-height:1.5;'
            f'color:#ffffff">{_esc(email.summary)}</td></tr>'
        )
    out.append("</table>")
    if email.hero is not None:
        out += _hero(email.hero, band)
    out.append("</td></tr>")
    return out


def _hero(hero: Hero, band: str) -> list[str]:
    """A white card sitting on the banner: verdict and action in one glance."""
    out = [
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"'
        ' border="0" style="margin-top:18px">',
        '<tr><td bgcolor="#ffffff" style="background-color:#ffffff;'
        'border-radius:8px;padding:16px 18px">',
        f'<div style="font-size:16px;line-height:1.34;font-weight:700;'
        f'color:{_INK}">{_esc(hero.title)}</div>',
    ]
    if hero.detail:
        out.append(
            f'<div style="padding-top:6px;font-size:13px;line-height:1.5;'
            f'color:{_INK3}">{_esc(hero.detail)}</div>'
        )
    if hero.value:
        out.append(
            f'<div style="padding-top:10px;font-size:22px;line-height:1.2;'
            f'font-weight:700;font-family:{_MONO};color:{_INK}">'
            f"{_esc(hero.value)}</div>"
        )
    url = _safe_url(hero.button_url)
    if hero.button_label and url:
        # Table-cell button: a styled <a> alone is unreliable in Outlook.
        # Tap target is 14px padding + 20px line box = 48px, over the 44pt
        # minimum Apple's HIG asks for.
        out += [
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0"'
            ' style="margin-top:14px" width="100%">',
            f'<tr><td align="center" bgcolor="{band}"'
            f' style="background-color:{band};border-radius:7px">',
            f'<a class="btn" href="{url}" style="display:inline-block;'
            f'padding:14px 22px;font-size:14px;line-height:20px;font-weight:700;'
            f'color:#ffffff;text-decoration:none">{_esc(hero.button_label)}</a>',
            "</td></tr>",
            "</table>",
        ]
    out += ["</td></tr>", "</table>"]
    return out


def _scope(email: MonitorEmail) -> list[str]:
    """What was being watched, as wrapped chips.

    Chips rather than one long line: a single unbroken monospace run is what
    makes a phone zoom the whole email out to fit it.
    """
    out = [
        f'<tr><td class="px" bgcolor="{_SUNKEN}"'
        f' style="background-color:{_SUNKEN};padding:15px 28px">',
        '<div style="font-size:11px;line-height:1;font-weight:700;'
        f'letter-spacing:.1em;color:{_INK3}">{_esc(email.scope_label)}</div>',
        '<div style="padding-top:9px">',
    ]
    for chip in email.scope:
        out.append(
            '<span style="display:inline-block;margin:0 6px 6px 0;'
            f'padding:5px 9px;background-color:#ffffff;border:1px solid #dfe4ea;'
            f'border-radius:5px;font-family:{_MONO};font-size:12px;'
            f'line-height:1.35;color:{_INK2}">{_esc(chip)}</span>'
        )
    out += ["</div>", "</td></tr>"]
    return out


def _body(email: MonitorEmail) -> list[str]:
    blocks: list[list[str]] = []
    if email.meters:
        blocks.append(_meters(email.meters))
    for group in email.groups:
        blocks.append(_group(group))
    if email.note:
        blocks.append([
            f'<div style="font-size:13.5px;line-height:1.6;color:{_INK2}">'
            f"{_esc(email.note)}</div>"
        ])
    if not blocks:
        return []
    out = [f'<tr><td class="px" style="padding:20px 28px">']
    for i, block in enumerate(blocks):
        if i:
            out.append(
                '<div style="font-size:0;line-height:0;height:18px">&nbsp;</div>'
            )
        out += block
    out.append("</td></tr>")
    return out


def _meters(meters: tuple[Meter, ...]) -> list[str]:
    out = [
        '<div style="font-size:11px;line-height:1;font-weight:700;'
        f'letter-spacing:.1em;color:{_INK3};padding-bottom:12px">'
        "WHAT IS CONSTRAINED</div>",
    ]
    for i, meter in enumerate(meters):
        colour = ROW_STATES.get(meter.state, ROW_STATES["idle"])
        pad = "padding-top:14px" if i else "padding-top:0"
        out += [
            f'<table role="presentation" width="100%" cellpadding="0"'
            f' cellspacing="0" border="0" style="{pad}">',
            "<tr>",
            f'<td style="font-size:13px;line-height:1.4;font-weight:600;'
            f'color:{_INK2}">{_esc(meter.label)}</td>',
            f'<td align="right" style="font-family:{_MONO};font-size:12.5px;'
            f'line-height:1.4;font-weight:700;color:{colour}">'
            f"{_esc(meter.value)}</td>",
            "</tr>",
            # The track is a percentage-width nested table, not a fixed pixel
            # width, so it stays fluid on a phone.
            '<tr><td colspan="2" style="padding-top:7px">',
            '<table role="presentation" width="100%" cellpadding="0"'
            ' cellspacing="0" border="0" bgcolor="#e4e8ed"'
            ' style="background-color:#e4e8ed;border-radius:5px">',
            f'<tr><td width="{meter.percent}%" height="10" bgcolor="{colour}"'
            f' style="width:{meter.percent}%;height:10px;font-size:0;'
            f'line-height:0;background-color:{colour};border-radius:5px">'
            "&nbsp;</td>",
            f'<td width="{100 - meter.percent}%"'
            f' style="width:{100 - meter.percent}%;font-size:0;line-height:0">'
            "&nbsp;</td></tr>",
            "</table>",
            "</td></tr>",
            "</table>",
        ]
    return out


def _group(group: Group) -> list[str]:
    """A labelled group of service rows.

    This is a real data table and so it does NOT get `role="presentation"` --
    the defect this renderer exists partly to fix. Only the layout scaffolding
    around it is marked presentational.

    Each row is two lines by construction: name and tail together, detail
    underneath. That is the mobile shape, used at every width, which removes
    the three-fixed-column squeeze that left 32px for the detail text at
    375px.
    """
    out = [
        '<div style="font-size:11px;line-height:1;font-weight:700;'
        f'letter-spacing:.1em;color:{_INK3};padding-bottom:10px">'
        f"{_esc(group.label)}</div>",
        '<table width="100%" cellpadding="0" cellspacing="0" border="0"'
        f' style="border:1px solid {_HAIR};border-radius:8px">',
    ]
    last = len(group.rows) - 1
    for i, row in enumerate(group.rows):
        colour = ROW_STATES.get(row.state, ROW_STATES["idle"])
        border = "" if i == last else f"border-bottom:1px solid {_HAIR_SOFT};"
        out += [
            "<tr>",
            f'<td style="{border}padding:12px 16px">',
            '<table role="presentation" width="100%" cellpadding="0"'
            ' cellspacing="0" border="0">',
            "<tr>",
            f'<td class="stack" style="font-size:14px;line-height:1.4;'
            f'font-weight:600;color:{_INK}">'
            f'<span style="display:inline-block;width:9px;height:9px;'
            f'border-radius:5px;background-color:{colour};margin-right:9px">'
            f"</span>{_esc(row.name)}</td>",
        ]
        if row.tail:
            out.append(
                f'<td class="stack tailcell" align="right"'
                f' style="font-family:{_MONO};font-size:13px;line-height:1.4;'
                f'font-weight:700;color:{colour}">{_esc(row.tail)}</td>'
            )
        out.append("</tr>")
        if row.detail:
            out.append(
                f'<tr><td colspan="2" style="padding-top:5px;font-size:13px;'
                f'line-height:1.5;color:{_INK3}">{_esc(row.detail)}</td></tr>'
            )
        out += ["</table>", "</td></tr>"]
    out.append("</table>")
    return out


def _footer(footer: str) -> list[str]:
    return [
        f'<tr><td class="px" bgcolor="{_FOOT}"'
        f' style="background-color:{_FOOT};border-top:1px solid #eceff2;'
        f'padding:16px 28px;font-size:12px;line-height:1.65;color:{_INK3}">'
        f"{_esc(footer)}</td></tr>",
    ]
