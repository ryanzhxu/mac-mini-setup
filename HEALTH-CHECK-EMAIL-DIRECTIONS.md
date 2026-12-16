# Health-check email — research and layout directions

Date: 2026-11-28, scope narrowed 2026-11-30
Status: **design accepted.** This file is now the research record and the
reasoning trail. The decisions that survived live in two places:

- `MONITORING-EMAIL-CHASSIS.md` — the spec (states, layout, mobile rules,
  client constraints, the jobstate contract)
- `~/.claude/skills/monitoring-notifications/SKILL.md` — the skill that wires a
  new app into monitoring email, including the parameter interview

**Scope narrowed 2026-11-30:** this chassis is for Ryan's own monitoring and
health-check email only. Each app's business email — a found listing, a fare,
an opened slot — is themed to that app's own purpose and does not use this
layout. The status-report frames below (V4.1–V4.3, A–D "found"/"routine") are
therefore kept as *reference for what a good app email looks like*, not as a
template those apps must adopt.
Figma: `Health-check email template — directions`, file key `gfyVXspC8dNF5444idzCpi`
(Ryan's Figma Drafts, private). Live proposals are on page **"From scratch — v2"**.

Placement note: this sits in `mac-mini-setup` because that is where the work was
asked for, but the subject is the shared format across nine apps. It may belong
next to `hk-td-queue-watcher/docs/superpowers/specs/2026-11-19-status-email-design.md`,
which is the origin of the vendored `status_email.py`. Ryan's call.

## The ask

> "New layout designs for these kind of reporting emails. They must clearly
> indicate what the user was looking for exactly, to be eye catchy." Reusable
> as one template across all the apps. Later: *"don't follow any of the
> existing design we've had and imagine we're starting from scratch."*

The existing chassis — a saturated verdict band with a white headline over a
white card of tinted slots, "direction B / Signal band" from the 2026-11-19
spec — is **out of scope by instruction**. An earlier set of three directions
that still wore it is parked on page "Page 1" for contrast only.

## What each app is actually looking for

The criteria block has to render four different data shapes. This is the
constraint that kills any single-purpose design.

| App | Criteria, as it exists in code | Shape |
|---|---|---|
| `apple-refurb-watcher` | `MIN_GENERATION = 16`, `WANTED_VARIANTS = ("Pro","Pro Max")`, `MIN_STORAGE_GB = 256`, `REGIONS`, physical-SIM requirement | faceted filters |
| `hk-td-queue-watcher` | `WINDOW_START = 2027-02-01`, `WINDOW_END = 2027-02-22`, release window 17:40–18:30, `HEARTBEAT_HOURS = 3` | a date window |
| `domain-tools` | `watchlist.txt`, `EXPIRY_THRESHOLDS = (90, 30, 7)` | an enumerated watchlist |
| `mac-mini-setup` watchdog | `DEFAULT_MAX_AGE = 26h`, `DISK_MIN_PERCENT = 10`, `FAILURE_THRESHOLD = 3` | numeric thresholds |

**hk-td already has the criteria as data and throws it away.** `alerts.py:84`
flattens the window into the prose fragment `" — inside your travel window."`
The email says whether you matched, never what you asked for.

## Research findings

Four parallel researchers, ~40 sources opened. Every claim below traces to a
page that was actually fetched; gaps are recorded as gaps.

### Restating the rule is the strongest cross-vendor convergence

- **Healthchecks.io** prints `Period:` (or `Schedule:` + `Time zone:`) in the
  same `Details:` block as `Last ping:`. Source: `templates/emails/alert-body-text.html`.
- **CloudWatch** ships `Threshold`, `ComparisonOperator`, `EvaluationPeriods`,
  `DatapointsToAlarm`, `TreatMissingData` with every notification.
- **Datadog** embeds the monitor's query by default; hiding it is an opt-out.

### Only two verified patterns put criteria in front of a human

1. **Google Alerts** — raw query verbatim in the subject behind a fixed prefix:
   `Google Alert - "Frank Herbert" -mason`. Verified against a ten-year archive
   of real alert emails (gwern.net), not a help page.
2. **Keepa** — a per-notification `TrackingNotificationCause` enum
   (`DESIRED_PRICE`, `DESIRED_PRICE_AGAIN`, `IN_STOCK`…) plus the user's own
   `trackingListName`. Schema confirmed; rendered email not verified.

### Three things nobody does

- **No side-by-side rule vs measurement.** Everyone ships both; nobody pairs them.
- **Nobody says when they will next check.**
- **Nobody sends a zero-result email.** Indeed documents the silence outright:
  *"You might not get a daily or weekly email if there are no new jobs matching
  your search."* This is exactly the collapse `CLAUDE.md` forbids.

### "Could not check" is an identity, not a severity

Grafana emits synthetic `DatasourceNoData` / `DatasourceError` alerts with their
own labels, deliberately not covered by a silence on the original rule.
CloudWatch's `INSUFFICIENT_DATA` has its own action list. Precedent for the
fourth row of THE RULE.

### Defects this exposes in the current `status_email.py`

1. **`role="presentation"` is on the data table** (`status_email.py:303`). Email
   on Acid: *"if you're using a table for showing data you should leave this
   setting off those specific tables."*
2. **`font-variant-numeric: tabular-nums`** (line 288) is untracked by caniemail
   in any form — an authoritative null. The tile numerals are not aligning.
3. **The `fold` is worse than documented.** Gmail *replaces* `<details>`/
   `<summary>` with `<u></u>`, so `FULL TEXT` renders underlined, dead, above
   permanently-expanded content.
4. **540px is unsourced.** 600px is the only width a primary source supports.

### One upgrade available since September 2026

Gmail's iOS and Android apps now honour
`<meta name="color-scheme" content="light only">` (Email Markup Consortium,
2026-09-21, Google accounts only). Gmail still strips `prefers-color-scheme`
entirely, per Google's own CSS doc.

### Rules with a citation behind them

- Subject ≤ ~50 chars, verdict and number front-loaded (Postmark).
- Start the text with the status word (USWDS).
- Never colour alone — pair with a word and a glyph (WCAG 1.4.1 Level A;
  Carbon: *"at least two of: color, shape, or symbol"*; GOV.UK).
- 4.5:1 for text under 18pt, 3:1 for large text and status swatches (WCAG 1.4.3).
- Structure for layer-cake scanning, not F-pattern — NN/g rank F-pattern the
  *worst* of four, arising *"in the absence of subheadings"*.
- Keep the text/plain part complete (Postmark); accessibility, not deliverability.
- Gmail discards an entire `<style>` block on one CSS syntax error — confirmed
  by Google's own docs.

## The three themes (page "Themes — v3") — the live proposal

Ryan's correction, 2026-11-30: the earlier rounds designed *two emails shown
several ways*, not a theme. What is wanted is **one layout theme that every
email from every app uses** — alert, weekly digest, warning, recovery, silence
— where the app is content, not a design variable.

So each theme below is drawn **four times**: an annotated anatomy frame that
defines the skeleton, then three different report kinds from three different
apps. A theme that only works for one app fails visibly.

Shared across all three themes: 600px card on a 640px page, Inter + Roboto
Mono, no images, no verdict band, colour never the only cue, semantic tokens
named by role (`state/ok`, `ink/3`) never by app, and three app-neutral
components — `v3/FieldRow`, `v3/Item`, `v3/MetaPair`. All text verified
≥ 4.5:1 programmatically.

### Theme 1 · Gutter grid

A fixed five-slot skeleton: **masthead → scope rail → verdict line → field
blocks → footer**. Every fact in every email is one `FieldRow`
(gutter · label · value · tail) on a label column that is always 108px, so
nine apps line up on one grid. The gutter is the only colour in the email.
Drawn as: weekly digest (ai-news-digestor), warning (domain-tools), silence
(any scheduled job).

### Theme 2 · Editorial

Newspaper structure, no boxes at all: **kicker → headline → standfirst →
scope rail → ruled sections → box-out → colophon**. All hierarchy comes from
type size and rules, so it degrades gracefully when CSS is stripped. The
standfirst always names the scope and terms in prose, which is where "what was
looked for" lives for a reader who will not read a table. The single filled
block is the box-out, reserved for **WHAT THIS DOES NOT TELL YOU** — omitted
rather than filled with reassurance. Drawn as: weekly status (watchdog), fare
alert (cheap-flights-tracker), silence (ig-photo-archiver).

### Theme 3 · Inset-legend panels

A vocabulary of five panels — **SCOPE · RESULT · DETAIL · UNKNOWN · NEXT** —
any subset, always that order, each panel's name inset into its own top
border. A panel is omitted, never left empty. `SCOPE` is mandatory in every
report kind, which is the structural answer to "what was being looked for".
`UNKNOWN` is mandatory whenever anything could not be evaluated, and a grey
dot there is never a pass. Entirely white, which is what survives Gmail's
forced dark-mode recolouring. Drawn as: digest (domain-tools), alert
(hk-td-queue-watcher), recovery (any job).

## THE LIVE PROPOSAL — page "Signal banner — v4"

Ryan, 2026-11-30: keep the coloured banner from the original design — status
legible without reading — but make one layout that covers every email he
expects to receive, with links to each found candidate.

### The three email families

| Family | Sent when | Banner | Metrics allowed |
|---|---|---|---|
| **Status report** — apple-refurb-watcher, hk-td-search, cheap-flights-tracker | every scheduled run, found or not | green if found, slate if not | no — business facts only |
| **Health check** — any app's services | **only when something is wrong** | amber or red | yes |
| **Mac-mini server** — the box and everything deployed on it | **only when something is wrong** | amber or red | yes |

### Four banner states, and only four

- **FOUND** (green) — we found what you asked for. Never spent on anything else,
  so green in the inbox list always means "something to act on".
- **ROUTINE** (slate) — ran, nothing matched, nothing needed. Still sent.
- **DEGRADED** (amber) — working but constrained. Bottlenecks live here.
- **DOWN** (red) — a service is not running.

Every state pairs colour with a glyph and a word, so it survives greyscale,
colour blindness and Gmail's dark-mode recolouring (WCAG 1.4.1).

### Rules the layout enforces

1. **`LOOKED FOR` sits directly under the banner on every status report**, in
   monospace, read from config. "Nothing found" can never be confused with
   "nothing asked".
2. **The candidate title is the link**, one per result — never a single generic
   "view all". The email exists to act on a particular row.
3. **No operational metrics in status reports.** No disk tiles, no run counts.
   Meters appear only in the two health-check families, where they are the point.
4. **Health checks are never scheduled.** No green "all is well" email exists.

### The liveness trade, stated plainly

Dropping routine health-check email reintroduces the gap `CLAUDE.md` warns
about: a dead watchdog looks exactly like a healthy one. It is acceptable here
because liveness is proved **outside email** — `oracle-heartbeat.sh` pings an
independent Oracle box every 5 minutes and that box alerts via ntfy if the ping
goes stale — and because status reports stay routine, so their silence is also
a signal. If that Oracle path is ever removed, this decision has to be revisited.

### Frames

`V4.0` anatomy + the four banner states · `V4.1` status/found (apple-refurb,
two candidates, two links) · `V4.2` status/found (cheap-flights, under-ceiling
plus closest-above) · `V4.3` status/routine (hk-td-search, nothing found) ·
`V4.4` health check/down (ig-photo-archiver) · `V4.5` mac-mini/degraded
(RAM vs SSD meters, six deployed apps).

### Parked

Page "Themes — v3" (three app-neutral themes), "From scratch — v2" (four
app-specific directions), "Page 1" (the first three). Reference only. Ideas
still worth harvesting: the v2 heartbeat run-strip, and the v3 `UNKNOWN` panel
for anything that could not be evaluated.

## Attention variants — page "Attention — v5"

Four ways to make the verdict land in five seconds, all keeping the v4 rules.
Each drawn in three states.

- **A · Number first** — a 68px numeral is the hero (`2`, `0`, `93%`). The eye
  reads magnitude, then the noun beside it.
- **B · Glyph block** — a 92px solid tile holding ✓ / — / ✕ in a darker shade of
  the state colour. The only variant that survives a thumbnail and full
  greyscale, because shape carries the verdict and colour only reinforces.
- **C · Full-bleed colour** — the whole page is the state colour with a white
  card floating on it. Strongest inbox presence, most dependent on
  `color-scheme: light only` to stop Gmail iOS repainting it.
- **D · Hero card** — the one thing to act on is lifted onto the banner as a
  white card with its own button. The only variant whose five-second read ends
  in a click target rather than a fact.

Recommendation: **B's glyph tile for the signal, D's hero card for the body.**

## Mobile — page "Mobile 375 — v5m"

The desktop frames are 600px compositions and **none of them were mobile-safe
as drawn**. Measured, not assumed:

| Failure at 375px | Measurement |
|---|---|
| `ServiceRow` collapse | fixed children (dot 8 + name 126 + tail 104) + gaps + padding = 303px of 335px → **32px** left for the detail column |
| Starved rows | **15** rows left under 140px for their flexible column |
| Tap targets | **34 under 44pt** — titles 20px, "Open ›" 16px, buttons 43px |
| Scope line | a **72-character** monospace line ≈ 540px wide, forcing zoom-out |
| Body copy | 9.5–12.5px, under the mobile legibility floor |

### The mobile rules, now proved at 375px

1. **Nothing is a side-by-side row that cannot survive 335px.** Candidates stack
   title → meta → value + button. ServiceRows put name and tail on one line and
   let the detail wrap underneath.
2. **Tap targets ≥ 44pt.** Buttons measure **48px**; the whole candidate row is
   the anchor at **134px** minimum.
3. **The scope line becomes wrapped chips**, one facet per chip, so no single
   monospace run can exceed the viewport.
4. **13px floor on anything a human reads.** 11px is reserved for uppercase
   tracked labels, which are signposts rather than reading matter (17 nodes at
   11px, 1 at 12px, all uppercase bold).
5. **Meters are fluid**, never a fixed track width.
6. **Banner type scales**: 68px numeral → 60px, 92px glyph tile → 56px.

Verified on the mobile page: 0 collapsed nodes, 0 overflowing nodes, 0 starved
rows, 0 contrast failures, minimum button height 48px.

## Round two research — 2026-11-30

Three researchers, scoped to what round one missed. Round one read docs and
payloads; this round read **the default email templates themselves**.

### Field inventory from seven default templates

Alertmanager, Grafana, Zabbix, Nagios, Icinga2, Uptime Kuma, Netdata.

**The five-field core** — state verb first in the subject (7/7), entity name in
the subject (7/7), timestamp (6/7), observed value or check output (6/7), host
(6/7). That core is the genre; the chassis has all five.

**What almost nobody includes**

- **threshold / evaluated rule: 1/7.** Only Netdata, which prints
  `calc_expression` and its substituted parameter values. Six of seven give the
  number and leave you to recall the limit. Our scope chips put it back.
- **ack / silence link: 1/7** (Grafana). Zabbix reports ack *state*, no link.
- **runbook as a first-class button: 1/7** (Grafana).
- **grouping N alerts into one email: 2/7.**
- **separate recovery template: 1/7** (Zabbix — and its recovery subject leads
  with duration, `Resolved in {EVENT.DURATION}`).
- **explicit "could not look": 0/7.** Nagios/Icinga `UNKNOWN` and Uptime Kuma
  `PENDING` are more values in the same status field, styled identically.
  THE RULE has no prior art to copy. `BLOCKED` is not cleverness; it is a gap.

Note the apparent conflict with round one, which found rule-restatement to be
the strongest convergence. Both hold at different layers: CloudWatch ships
`Threshold` in the SNS *payload*, Datadog embeds the *query*, Healthchecks
prints `Schedule:` in its Details block — but the rendered default templates
mostly drop it.

### Periodic report anatomy

Consensus spine across UptimeRobot, Uptimia, Pingdom, Snyk, Dependabot,
Trusted Advisor, Sentry, Grafana:

**scope → headline verdict/count → needs-action exceptions → healthy remainder
as a count → per-item breakdown → optional raw detail last.**

Charts are never load-bearing except in Grafana/Datadog, which are
artifact-delivery tools (the signal lives in pixels — the anti-pattern).

How the good ones make a quiet period readable:

- **report coverage, not events** — Snyk's documented zero case lists active
  projects, known vulnerabilities and total dependencies. "Checked 14, found 0"
  is information; "0" is not.
- **guarantee the denominator** — Snyk: "Individual Projects cannot be excluded
  from Weekly reports." A quiet report is trustworthy only if nothing was
  filtered out.
- **count the silent majority** — UptimeRobot: the failures, "plus how many
  other monitors stayed at 100%".
- **verdict as a word** — "SLA met", "No problems detected (green)".
- **count in the subject** (Uptimia), so a quiet week is triaged unopened.
- **a forward-looking block** (Uptimia's SSL/domain expiries) so a period with
  no incidents still has a reason to exist.

**No monitoring product in the set adopts silence-on-zero.** Every verified
periodic report sends on a quiet period; suppression, where offered, is
per-incident and never the scheduled report.

**Hazard to design against:** AWS Trusted Advisor's weekly summary reflects the
last check refresh, and on Developer/Basic plans refresh is manual — a stale
green is indistinguishable from a fresh green. A major product failing THE RULE
in production. A quiet report must timestamp *when it last actually looked*.

### What practitioners say

- **PagerDuty's four required fields**: descriptive title; the metric that
  triggered it; why it matters; clear steps to resolve **or** a runbook link —
  "alerts with neither of these things are useless." Also: "receiving no data
  is the same as breaking your threshold."
- **Nobody argues for an unconditional all-clear email to a person.** Periodic
  signals are defended on exactly two grounds — proving the alerting pipeline
  works (Prometheus Watchdog alert) and proving a scheduled job still exists
  (dead-man's-switch) — and in both the destination is **a machine in a
  different failure domain**, which is what `oracle-heartbeat.sh` already is.
- The one defended human-facing periodic artefact is Ewaschuk's daily report,
  conditional on **a named person triaging it**. Here that person is Ryan,
  which is why "scannable in two seconds" is a requirement, not a nicety.
- **Dead-man's-switch hazard**: a practitioner account of a switch that paged
  once and went silent through ~43 days of downtime. The missing piece was a
  third *unknown* state — a never-seen heartbeat has no `last_seen` and must be
  recorded without alerting, and a resolved-once alert must re-fire.
- Disagreements, as disagreements: runbook mandatory (PagerDuty) vs bounded
  (Julian — if it is copy-pasteable commands, automate it and delete the alert);
  email as a channel (Julian: never; Ewaschuk: acceptable if owned).

**Honest nulls:** no primary survey data on alert-email effectiveness exists —
the circulating percentages are vendor-relayed and were not cited. Reddit is
unreachable from this toolchain, so community evidence is Hacker News only.
Backup/cron job-runner report anatomy is **unresearched** (dupReport wiki
unreachable twice) — the closest analogue to this setup is the one category
with nothing verified.

### Gaps this opened in the shipped chassis

Measured against the renderer, not recalled:

| Gap | Source |
|---|---|
| next action per failure | PagerDuty field 4 |
| link to live state / log per row | Prometheus "link to relevant consoles" |
| runbook field | **defect** — the skill asks for `runbook_url`, the renderer has no field for it |
| ack / silence link | Grafana |
| stable event id | Zabbix `{EVENT.ID}` |
| duration promoted to subject | Zabbix recovery |
| healthy remainder as a count | UptimeRobot, Snyk |
| coverage / denominator on a quiet week | Snyk zero case |
| forward-looking expiries block | Uptimia |

Rendered against the mini's real job state, Monday's digest is **9 jobs, 1
needing attention, 8 healthy** — eight of nine rows are things that are fine,
which is the concrete argument for collapsing them to a count. Note that
`bubblewaffle-classify` counts as healthy at 4.2 days old, so if the healthy
set collapses, *longest gap* is the number that must survive.

## Open decisions for Ryan

1. Which attention variant (A–D, or B+D as recommended), then I write the
   implementation spec and change `status_email.py`.
2. Whether a fifth state is needed for "ran but was prevented from looking"
   (Queue-it blocking, site 500ing) — today it lands on DEGRADED, which reads
   as "the machine is unwell" rather than "the search was blocked".
3. Where this document lives (see placement note at the top).

## Known limitation of the mockups

Figma renders them in **Inter**; the real emails use
`-apple-system,BlinkMacSystemFont,'Segoe UI',Arial`, which is SF Pro on macOS.
SF Pro is installed locally but does not render through the Figma plugin API
here, so Inter is a stand-in. Expect the real email to look slightly tighter.
