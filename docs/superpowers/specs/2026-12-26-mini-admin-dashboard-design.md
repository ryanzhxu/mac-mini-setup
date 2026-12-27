# Mini Admin Dashboard — design

**Status:** approved design, not yet planned or built.
**Repo:** `mac-mini-setup` (this repo provisions the machine; the dashboard itself
is infrastructure *for* the machine's jobs, not a per-project app, so it lives
here rather than in any one job's own repo).

## Intent and why

Today the only way to see whether a mini job is healthy, toggle one on or off,
force a run, or read its log is to SSH into the mini and read files by hand.
That's fine at a desk, awkward from a phone, and impossible without either the
LAN or an active Tailscale session (which has already failed mid-session once
this cycle — the MacBook's Tailscale client was installed but not logged in,
and had to be started by hand before the mini was reachable at all). Ryan
wants a web dashboard that shows every job's status, lets him flip jobs on/off
and trigger runs on demand, and shows what each job is costing the mini (and,
for the one Cloudflare-hosted project that depends on the mini, what it's
costing there too) — reachable from his phone or laptop without needing a VPN
client running first.

## Goals

- See all 12 LaunchAgents across the mini's 7 dependent projects at a glance,
  grouped by project, with status (OK / WARN / OFF).
- Toggle any job on or off.
- Trigger "run now" on any job on demand.
- See each job's last run: when, how long it took, its jobstate note, and a
  tail of its actual log file.
- See each job's resource cost on the mini (CPU time, peak memory, duration
  per run — or a live CPU%/RSS reading for the one continuous listener).
- See Cloudflare Worker metrics (requests, errors, KV writes, CPU time) for
  `bubble-waffle-ordering`, the one Cloudflare-hosted project that actually
  depends on the mini.
- Reachable from both phone and laptop, from anywhere, behind one password,
  with no VPN client required.

## Non-goals

- **Multi-run history.** Only the *last* run is shown (Ryan's explicit call).
  This matters architecturally: it means the dashboard can read directly from
  the `~/.jobstate/<name>.json` files every job already writes, with no new
  history-tracking file on the mini.
- **Cloudflare metrics for anything other than `bubble-waffle-ordering`.**
  Ryan's other Cloudflare-hosted projects (`cheap-flights-tracker`,
  `personal-site`, etc.) don't depend on the mini and are explicitly out of
  scope here.
- **Strong auth.** One shared plain password, no 2FA — Ryan's explicit call,
  made knowing what the page controls (jobs that email him about a driving-test
  slot, a flight deal, etc.).
- **Editing schedules, plists, or job code from the UI.** Not discussed, not
  assumed; on/off and run-now are the only mutations in scope.

## Anti-goals

- **The mini must never accept a direct inbound connection.** This repo's
  `CLAUDE.md` and `MAC-MINI-INBOUND-HOSTING-DECISION.md` already settled this
  for the whole machine (permanently unpatched Monterey; "the shape is
  Cloudflare Tunnel... never an inbound port"). This project doesn't reopen
  that question — it uses the exact shape already pre-approved there.
- **A silent failure must never look like success.** This repo's whole reason
  for the jobstate/watchdog/healthchecks.io stack is "a job that cannot tell
  you it is broken does not get scheduled." The dashboard inherits that:
  "could not reach the mini" and "reached the mini, job is fine" must never
  render the same way.
- **No VPN dependency for the end user.** This was the explicit point of
  choosing the Cloudflare Tunnel + Worker shape over a Tailscale-only one.

## Constraints

- **Mac mini hardware/OS.** Intel `Macmini7,1`, macOS Monterey (permanently
  unpatched, no Homebrew — ever, by design), 8 GB RAM with very little
  headroom (~380 MB free / ~400 MB swap already in use, last measured). Any
  new process added to the mini must be lightweight and must not compete with
  `hk-td-queue-watcher`'s Chromium runs, which is the reason this machine
  exists.
- **Existing per-project provisioning conventions** (`MAC-MINI-SETUP-STATUS.md`
  → *Conventions for per-project provisioning*): absolute paths in any plist
  (launchd reads no shell profile), `uv`-managed Python or stdlib-only
  (stdlib preferred — it sidesteps the absolute-path trap entirely, as
  `markdelete.py` and `domain-tools` already demonstrate), and every scheduled
  piece reports to `~/.jobstate/` and `hc-ping.sh`.
- **`~/.jobstate/<name>.json` is the only per-job state that exists today**
  (`last_success`, `last_failure`, `consecutive_failures`, `note`). No
  run-history beyond the last run — which matches the non-goal above, so no
  new history file is needed for that part. A **new** per-job metrics file
  (see Resource cost below) is additive, not a replacement.
- **The mini is reachable today only by SSH**, over LAN or Tailscale. There is
  no existing inbound web server of any kind on it.

## Architecture (decided)

```
 phone / laptop, anywhere, no VPN
        │  https://<dashboard-domain>, one shared password
        ▼
 Cloudflare Worker  — serves the UI, checks the password (session cookie),
        │              queries Cloudflare's own GraphQL Analytics API directly
        │              for bubble-waffle-ordering's Worker metrics
        │  proxies authenticated requests, carrying a Cloudflare Access
        │  service token the Worker holds (never shipped to the browser)
        ▼
 Cloudflare Access  — gates the tunnel hostname; only a request carrying the
        │              Worker's service token is let through
        ▼
 cloudflared tunnel — dials OUT from the mini to Cloudflare; the mini never
        │              accepts an inbound connection
        ▼
 control API on the mini — bound to loopback, reached only through the tunnel
        │              reports its own heartbeat to healthchecks.io, like
        │              every other job on this box
        ├─ list jobs + status   → launchctl list + ~/.jobstate/*.json,
        │                         status computed with watchdog.py's own
        │                         assess() thresholds (not a second copy)
        ├─ toggle on/off        → launchctl enable/disable (reboot-persistent;
        │                         see "Toggle on/off" below — NOT load/unload)
        ├─ run now              → execute the job's own wrapper script,
        │                         capture exit code + duration, update jobstate
        └─ tail a job's log     → last ~200 lines of its log file, not the
                                   whole file
```

- **Access:** one URL, one plain shared password (Worker-side check, session
  cookie after login). Exact domain name is left to the builder.
- **Transport:** `cloudflared` on the mini, outbound-only — the one shape this
  repo's own inbound-hosting decision already pre-approved.
- **API trust boundary (decided after builder-check review):** the tunnel's
  hostname sits behind **Cloudflare Access**, gated by a **service token**
  that only the dashboard's own Worker holds. A browser never sees or needs
  it — the end-user boundary stays the one plain password. This was an open
  question in the first draft of this doc; Ryan picked Access + service token
  over a hand-rolled shared-secret header, trading more one-time Zero Trust
  setup for using the platform's own access-control layer instead of custom
  code on a backend that can run `launchctl` and execute job scripts.
- **Toggle on/off (decided after builder-check review):** uses `launchctl
  enable`/`disable` (the plist's `Disabled` state), **not** plain
  `load`/`unload`. This is reboot-persistent, which plain unload is not — this
  box auto-logs-in and resumes jobs after a power cut by design (see this
  repo's `CLAUDE.md`), so a merely-unloaded job would silently re-enable
  itself after the next outage, reversing Ryan's decision without telling him.
  **This also means `watchdog.py`'s `launchagent_health()` needs a small
  update**: today it treats any installed-but-not-loaded plist as a problem
  worth a degraded-health email. It needs to recognize a deliberately-disabled
  job as expected-off rather than broken, or every dashboard toggle-off would
  immediately trigger a false-alarm email from the very system meant to catch
  real silent failures. This is in scope for this build — it touches shared
  monitoring code, not just new code, which is why it's called out explicitly
  rather than left implicit.
- **Control API on the mini:** a small, lightweight process — stdlib Python
  preferred, per the `markdelete.py`/`domain-tools` precedent, to avoid the
  `uv`/venv absolute-path trap entirely unless a dependency genuinely needs it.
  It reports its own heartbeat to healthchecks.io like every other scheduled
  piece on this box (decided after builder-check review: this new daemon is
  itself a new crash surface and the only remote channel for seeing anything
  else's health, so it gets held to the same "a job that cannot tell you it is
  broken does not get scheduled" bar as the rest of this repo, per its own
  anti-goals above — not an exception).
- **Dashboard status (decided after builder-check review):** OK/WARN/OFF is
  computed using `watchdog.py`'s existing `assess()` thresholds (its
  `max_age_seconds` per job, its `FAILURE_THRESHOLD` of 3 consecutive
  failures) rather than a second, independently-computed definition — so the
  dashboard and the watchdog's own emails can never disagree about whether the
  same job is healthy.
- **Resource cost metrics:** jobs here are periodic, not always-running, so
  "cost" is captured *per run* (CPU time, peak memory, duration) by a thin
  wrapper around each job's invocation, written to a small metrics file next
  to `~/.jobstate/`. The one exception is `mi-scale-logger`, a continuous
  listener — for that one job the dashboard shows a live CPU%/RSS snapshot
  instead of a per-run number.
- **Cloudflare Worker metrics:** queried directly by the dashboard's own
  Worker via Cloudflare's GraphQL Analytics API (an account-scoped API token
  stored as a Worker secret). This path never touches the mini at all.

## Scope: the 12 jobs

| Project | Jobs |
|---|---|
| `hk-td-queue-watcher` | `hktd-check` (20 min), `hktd-watcher` (daily), `hktd-report` (daily), `hktd-digest` |
| `apple-refurb-watcher` | `refurb-check` (hourly), `refurb-digest` (12h) |
| `domain-tools` | `domainwatch` (daily 08:15) |
| `cathay-redemption-watcher` | `cathay-redemption-watcher` (daily) |
| `bubble-waffle-ordering` | `bubblewaffle-menusync` (weekly) — plus its Cloudflare Worker's metrics |
| `mi-scale-logger` | `mi-scale-logger` (continuous listener) |
| `mac-mini-setup` | `watchdog` (hourly), `markdelete` (daily) |

## UI design (decided)

Explored six fully different visual directions before picking one — all six
live in `design/mini-admin-dashboard.figcraft` in this repo, with realistic
sample data, for reference. The chosen direction, **Ops Console** (dark, dense
table grouped by project), was rebuilt properly in
`design/mini-admin-ops-console.figcraft`:

- **Built from local FigCraft components**, not redrawn shapes, for the
  pieces that actually repeat across every row: `Toggle` (variant `State`:
  On/Off), `StatusPill` (variant `Status`: OK/WARN/OFF), `RunButton` (single,
  no variant — its look never changes). Editing a main component now
  propagates to every instance. Per-row text (job name, schedule, last run,
  duration, mem) stays plain text — that's data that differs per row, not a
  repeated visual pattern, so it was deliberately *not* turned into a bound
  component property.
- **All corners are squared off** (0 corner radius) across every element —
  pills, buttons, toggles, stat tiles, group bars, the Cloudflare panel —
  Ryan's explicit styling call.
- **Job detail — slide-over panel.** Clicking a job's status pill (or its row)
  opens a panel docked to the right, over a dimmed copy of the table with the
  clicked row highlighted. The panel shows: job name + project, status pill +
  schedule, last-run/duration/mem stat tiles, the jobstate note, an Enabled
  toggle, a Run Now button, and a capped log tail (last ~200 lines, newest at
  the bottom, "View full log" for more than that). It reuses the same
  `Toggle`/`StatusPill`/`RunButton` component instances rather than redrawing
  controls for the panel.
- **Mobile behaviour:** the table does **not** collapse to a different layout
  on a phone. It keeps the one dense table and scrolls horizontally on narrow
  screens (Ryan's explicit call — cheapest to build, one single layout to
  maintain, traded against being less comfortable to scan on a small screen).

## What's left to the builder

- Exact domain name for the dashboard URL.
- The precise HTTP contract between the Worker and the mini's tunnel-exposed
  control API (routes, payload shapes, error format for "could not reach the
  mini" vs. a real job failure — this distinction is load-bearing, see
  Anti-goals).
- **Spike first, per this project's own standing rule:** how the per-job
  wrapper actually captures CPU time + peak memory on this specific machine
  (e.g. `/usr/bin/time -l` on macOS vs. a Python-side measurement) needs a
  real, timeboxed proof against a real job on the real mini before it's
  designed into every plist — "the page loads" is not "the number is real."
- Cloudflare Access (Zero Trust) configuration and service-token issuance for
  the Worker → tunnel path.
- The specific change to `watchdog.py`'s `launchagent_health()` to recognize a
  deliberately-`disable`d job as expected-off rather than a problem — scoped
  above, implementation left to the builder.
- Password storage and rotation mechanism (Worker secret; rotation process
  not discussed).
- Session/cookie expiry policy.
- Whether "Run now" blocks the UI until the job finishes or is fire-and-forget
  with polling — matters for `hktd-watcher`, whose real run takes ~42s.
- Log retention/size handling for the "View full log" path beyond the capped
  200-line tail.

## Reference files

- `design/mini-admin-dashboard.figcraft` — all six explored directions, sample
  data, for comparison.
- `design/mini-admin-ops-console.figcraft` — the chosen direction, built from
  real components, plus the job-detail slide-over panel.
