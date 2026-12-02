# Monitoring email chassis

The shared layout for **Ryan's own monitoring and health-check email only.**

Scope, decided 2026-11-30: this chassis covers "is the thing alive and well".
It does **not** cover an app's business email — a found listing, a fare, an
opened slot. Those are per-app, themed to that app's purpose, and must not be
forced into this layout. If a proposed email is about *what an app found*, it
belongs to the app. If it is about *whether an app is working*, it belongs here.

Design exploration and sources: `HEALTH-CHECK-EMAIL-DIRECTIONS.md`.
Mockups: Figma `gfyVXspC8dNF5444idzCpi`, pages "Attention — v5" and
"Mobile 375 — v5m".

## States

Five. Colour is never the only cue — every state carries a glyph and a word.

| State | Colour | Glyph | Means | Sent |
|---|---|---|---|---|
| `OK` | `#15803d` | ✓ | healthy | only as a recovery |
| `ROUTINE` | `#3f4e63` | — | ran, nothing to do | status reports only, not health |
| `BLOCKED` | `#6b4ea8` | ⦸ | ran but was prevented from looking | on occurrence |
| `DEGRADED` | `#a4560a` | ! | working but constrained | on occurrence |
| `DOWN` | `#a41414` | ✕ | not running | on occurrence |

`BLOCKED` is the fifth state added because "Queue-it returned 403" and "the mini
is low on RAM" are different problems and were previously both `DEGRADED`.
A blocked run is **not** a failure of the app and must not count toward
`consecutive_failures`; it is a failure to observe.

**Health-check email is never scheduled.** No green "all is well" email exists.
Liveness is proved outside email by **healthchecks.io**: each scheduled job
pings `start` then its exit code via `hc-ping.sh`, and the `watchdog` check is
pinged hourly by the watchdog itself. A dead mini stops pinging, and a service
in a different failure domain reports it.

That condition is load-bearing, not incidental. If the healthchecks.io path is
ever removed, this decision must be revisited — without it, a dead watchdog
looks exactly like a healthy one and nothing in this repo can tell you.

Superseded 2026-12-01: `oracle-heartbeat.sh` previously filled this role by
pinging an Oracle box every 5 minutes. Retired after healthchecks.io ran a
full day clean.

## Layout

Signal banner, then body. Slot order is fixed; a slot is omitted, never empty.

1. **Banner** — state colour, glyph + state word in a pill, `app · timestamp`,
   headline answering the question, one-line summary.
2. **Hero card** (optional) — the one thing to do, as a white card on the
   banner with its own button. Use when there is a single clear action.
3. **Scope** — what was being watched, read from config, never retyped.
4. **Body** — `ServiceRow` groups: dot + name + detail + tail.
5. **Meters** — resource bars. **Health-check emails only.** A status report
   never carries a metric that has no business meaning.
6. **Footer** — why this arrived, what happens next, where the logs are.

## Mobile rules — non-negotiable

Verified at 375px on the Figma mobile page.

1. No side-by-side row that cannot survive a 335px content width. Candidates
   stack title → meta → value + button; ServiceRows put name and tail on one
   line and let detail wrap below.
2. Tap targets ≥ 44pt. Buttons render at 48px; the whole row is the anchor.
3. The scope line is wrapped chips, one facet per chip. A single long
   monospace run makes a phone zoom the entire email out.
4. 13px floor on anything a human reads. 11px is only for uppercase tracked
   labels.
5. Meters are fluid width, never a fixed track.
6. Banner type scales down: numerals 68 → 60px, glyph tile 92 → 56px.

## Email-client constraints

Sourced in `HEALTH-CHECK-EMAIL-DIRECTIONS.md`; the load-bearing ones:

- Inline every critical style. Gmail discards an entire `<style>` block on one
  CSS syntax error (Google's own docs).
- `<meta name="color-scheme" content="light only">` — honoured by Gmail's apps
  since 2026-09-21, Google accounts only. Gmail strips `prefers-color-scheme`.
- No images. Most clients block them by default; the band is a table cell.
- `role="presentation"` on layout tables **only** — not on a real data table.
- Do not use `font-variant-numeric`; caniemail does not track it. Use a
  monospace stack for numeric columns.
- `<details>` is replaced by `<u></u>` in Gmail — content renders permanently
  expanded under a dead underlined label. Avoid, or neutralise with
  `u{text-decoration:none}`.
- 600px desktop width. Text contrast ≥ 4.5:1 (≥ 3:1 for ≥18.66px bold).

## The jobstate contract

Every scheduled job writes `~/.jobstate/<name>.json` via `jobstate.py`:
`last_success`, `last_failure`, `consecutive_failures`, `note`.

**`--max-age` must be set per job.** `jobstate.py` says so itself: the 26h
default will quietly hide an hourly job that has been dead since lunch. Pass
the job's real cadence plus a grace period.

The watchdog also scans `~/Library/LaunchAgents/com.ryanxu.*.plist` against
`launchctl`, so a job that was never bootstrapped — and therefore never wrote a
state file at all — does not read as "doesn't exist yet". A new job's
LaunchAgent label **must** start with `com.ryanxu.` or it is invisible.

## What the watchdog cannot see

`~/.jobstate/` only exists on the mini. The watchdog can never see a Cloudflare
Worker, an AWS Lambda, or anything on Oracle. An app not running on the mini
needs its own liveness path decided explicitly — it does not get monitoring by
default just because this chassis was used for its email.
