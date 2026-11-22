# Mac mini — project roadmap

**Single source of truth for what to move onto the Mac mini, in what order, and
exactly why each project needs it.** Written 2026-11-17, immediately after the
machine itself was finished and proven.

It is a work queue: pick the next unstarted item, open that project's own
session, and work it. Every migration belongs in the target project's repo —
`mac-mini-setup` provisions the machine and owns nothing application-specific.

**Progress, 2026-11-21:** item 1 (`hk-td-queue-watcher`) is on the box, and
`domain-tools` arrived without ever appearing in this queue — see "Unplanned
arrivals" at the end. Items 2–4 are unstarted. The authoritative list of what
is actually installed is the jobs table in `MAC-MINI-SETUP-STATUS.md`, not
this file.

- Machine state and conventions: `MAC-MINI-SETUP-STATUS.md` (here)
- Machine rationale and THE RULE: `CLAUDE.md` (here)
- Longer reference: `MAC-MINI-HOME-SERVER.md` (here)

| | |
|---|---|
| Host | `mac-mini` / `mac-mini.local`, `192.168.1.168` (DHCP, WiFi) |
| Reach it | `ssh mini` (key `~/.ssh/mini-ed25519`, no passphrase) |
| OS | macOS Monterey 12.7.6 — final release, permanently unpatched |
| Hardware | `Macmini7,1` Late 2014, Intel i5-4278U, 2c/4t, **8 GB soldered**, 500 GB SSD |
| Toolchain | `git` 2.37.1 (CLT), `uv` 0.13.9, Python 3.12.16, **no Homebrew ever** |
| Watchdog | live, hourly, mails `ryanxu.dev@gmail.com` |

---

## The rule that decides every case

**The mini is an outbound client, not an inbound server.**

Its scarce resource is *making requests from a residential IP, always-on, with
a real logged-in GUI session*. It is not a hosting platform: one residential
internet connection, one power circuit, one disk, no redundancy, and an OS that
will never receive another security patch.

So:

- **Move onto it:** anything that must originate traffic from a home IP, needs
  a real browser on a schedule, or needs to run while the MacBook is closed.
- **Leave on Cloudflare/Oracle:** anything serving other people over the
  internet. Edge presence, free TLS, DDoS absorption and real uptime all beat
  what this box can offer. Moving a user-facing Worker here is a downgrade.

A useful corollary: the mini does not make the MacBook more powerful. 8 GB + 24 GB
is not 32 GB, and the mini is slower per core than an M4 Pro. It makes the
MacBook **closable**.

---

## What every migration must honour

These are machine-level contracts. A migration that skips them produces a job
that can fail silently, which this machine is explicitly built to prevent.

### 1. Report to the watchdog

```bash
/usr/bin/python3 ~/bin/jobstate.py success <name> --max-age <seconds> --note "..."
/usr/bin/python3 ~/bin/jobstate.py failure <name> --max-age <seconds> --note "..."
```

`--max-age` is the job's real cadence **plus a grace period**. Setting it is not
optional: it is the only thing that lets one generic watchdog tell a healthy
hourly job from a daily job that died at lunch. The 26-hour default will hide
exactly that.

### 2. Absolute paths in every plist

**launchd reads no shell profile.** `~/.zshenv` exports `~/.local/bin`, which
makes `ssh mini 'uv ...'` work, and does nothing at all for a LaunchAgent.
A plist whose `ProgramArguments` says `uv` fails with "no such file or
directory" — *silently*. Use:

```
/Users/ryan/.local/bin/uv
/Users/ryan/.local/share/uv/python/cpython-3.12-macos-x86_64-none/bin/python3.12
```

…or wrap the command in `zsh -lc '...'`.

### 3. Rotate your own logs

The watchdog rotates its own log and nothing else. 440 GB of free space is not
an excuse: the disk is the single point of failure for every project here, and
the watchdog now alerts below 10% free. `hk-td-queue-watcher` already does this
correctly with a `wc -c`/`tail -c` check at the top of each wrapper script —
copy that pattern rather than adding a logrotate dependency.

### 4. Nothing starts itself

Installing a job and *enabling* a job are separate decisions. Provisioning
scripts should install and verify, then stop, and print the one command that
starts it.

---

## 1. `hk-td-queue-watcher` — **highest priority, impossible anywhere else**

Watches the Queue-it waiting room in front of the HK Transport Department's
driving-licence booking site, and emails what it saw.

### Why it requires the mini

This is the only project whose cloud failure is *proven* rather than suspected.
From its `README.md`:

> **Queue-it blocks datacenter IP ranges. Verified the hard way:**
>
> | Vantage point | Result |
> |---|---|
> | GitHub Actions runners | TCP handshake silently dropped |
> | AWS (Singapore) | blocked |
> | Oracle Cloud Tokyo (`168.138.211.214`) | `403` on every `enqueue`; the queue page itself returns *"your access has been restricted"* naming the IP |
> | Home residential connection | works — enqueue succeeds, queue passes, app loads |
>
> The Tokyo box 403'd on its very first run, before it had ever enqueued
> successfully, so this is a range block rather than behavioural flagging.
> Moving AWS → Oracle was treating a symptom. **Run it from a residential
> connection.**

A range block means no amount of pacing, header work or session hygiene fixes
it from a datacenter. There is no cloud provider that works. The residential IP
is not an optimisation; it is the only thing that makes the project possible.

### What is actually broken today

The README names the gap precisely:

> **Coverage is limited to hours the Mac is awake.** A sleeping or powered-off
> Mac runs neither job; this is a known gap until a dedicated always-on Linux
> box (still needing a residential IP) replaces it.

**The mini is that box.** Two concrete consequences of closing the gap:

- The MacBook workaround can be retired. The project currently requires
  `sudo pmset repeat wake MTWRFSU 00:55:00` on the MacBook, to wake it three
  minutes before the 00:58 firing. An always-on machine needs none of that —
  the mini is already `sleep 0`, `autorestart 1`.
- The watcher's firing schedule exists only because the host's timezone offset
  is uncertain: it fires at **00:58, 01:58 and 02:58 local**, one firing per UTC
  offset the host might sit at, because "firing twice is harmless, missing one
  is not." On a fixed, always-on box pinned to Vancouver this *could* be
  simplified — but it is defensive depth against DST, and the test
  (`tests/test_schedule.py`) asserts the committed plist. **Do not simplify it
  as part of the migration.** Move first, change behaviour later, separately.

### What to build

`provision-mini.sh` already exists in that repo and is already
username-agnostic (`$HOME`, `$REPO`), so it does not hardcode `/Users/ryan.xu`.
Work remaining:

1. Clone the repo on the mini; create the venv with `uv` (**not** Homebrew).
2. Install Chromium or point `TD_BROWSER_CHANNEL` at a real Chrome. **Verify
   first:** Chrome 150 was the last version supporting Monterey, which
   permanently pins the browser available here. Playwright's bundled Chromium
   may be the more durable choice; decide deliberately.
3. Install both plists with **absolute paths** (see contract 2 above).
4. Add `jobstate.py` calls to `run-watcher.sh` and `run-check.sh`.
   Suggested `--max-age`: the 20-minute checker gets `1800`; the nightly watcher
   gets `100000` (~27h).
5. Confirm `watcher.lock` still prevents the two jobs from fighting over one
   Queue-it session, now that both run unattended.
6. Leave the 20-minute checker **unloaded** until explicitly decided — see risk
   below.

### The cutover is atomic, not additive

**Both jobs were already loaded and running on the MacBook** as of 2026-11-17
23:55 (`com.ryanxu.hktd-check`, `com.ryanxu.hktd-watcher`, plus
`pmset repeat wake 0:55AM every day`).

`watcher.lock` is a **local file lock** and gives no mutual exclusion across two
machines. If the mini loads these jobs while the MacBook still has them, two
machines enqueue against Queue-it **from the same household IP**, doubling the
request rate against the project's own stated top anti-goal. So:

1. `launchctl unload` both jobs on the MacBook
2. `sudo pmset repeat cancel` on the MacBook — that 00:55 wake exists only to
   serve these jobs, and the mini never sleeps
3. *Only then* load on the mini

Timezone was verified identical on both machines (`America/Vancouver`), so
schedule semantics do not change across the move.

### Risks specific to this migration

- **`StartInterval` 1200 s is a floor, not a tuning knob.** The README is blunt:
  *"getting the home IP range-blocked by Queue-it is the project's top
  anti-goal."* Running this from the mini puts the **household** IP at stake,
  not a disposable cloud IP. If Queue-it range-blocks the home connection,
  every other project on this list that needs a residential IP dies with it,
  and so does ordinary browsing of that site. This is the single largest risk
  in this entire document.
- **Disk growth.** 48 checks/day leave `artifacts/check-<timestamp>/` behind and
  reach *"roughly 3 GB by the Feb 2027 travel window"* without cleanup.
  `run-check.sh` already deletes artifacts older than 7 days — verify that
  survives the move, because the watchdog's 10%-free alert is a backstop, not a
  fix.
- **Deadline.** The travel window is Feb 2027. This is the only item here with a
  date attached.

---

## 2. `clinic-booking` — **biggest architectural win**

Books clinic appointments for Ryan's grandmother via CognisantMD's Ocean widget.

### Why it requires the mini

This one is *not* IP-blocked. It is **quota-fragmented, and paying for it in
duplicated code.** From its `CLAUDE.md`:

> Availability checking used to run inside the Worker too, using Cloudflare's
> Browser Rendering. That has a **10-minute/day free quota**, shared across the
> whole account no matter what triggers it — normal development testing alone
> was enough to exhaust it and **silently break the scheduled checks for
> hours.**

So checking was moved out to GitHub Actions for its separate 2,000 min/month
budget. The price:

> There are two near-identical implementations of the Ocean site interactions as
> a result:
> - `worker/src/oceanFlow.js` — Puppeteer, booking only…
> - `checker/lib/oceanFlow.js` — Playwright, checking only…
>
> Same site, same steps, different browser APIs because Cloudflare Workers and
> GitHub Actions runners don't share one. **If Ocean's UI changes, both need
> updating.**

The mini collapses this. One always-on machine with one real browser has no
daily rendering quota and no monthly minute budget, so **checking and booking
can share a single implementation.** This is the only project on this list
where moving to the mini *deletes* code rather than relocating it — the
duplication exists purely because two hosting environments couldn't share a
browser API, and the mini removes the second environment.

Two supporting reasons:

- **Latent IP risk.** GitHub Actions runners are datacenter IPs. A healthcare
  booking portal is exactly the sort of target that eventually bot-blocks them.
  Moving to a residential IP removes a failure that hasn't happened yet.
- **The silent-failure mode is already covered.** *"Silently break the scheduled
  checks for hours"* is precisely the fourth state the watchdog now catches. On
  the mini, a stalled checker emails you.

### What to build

1. Port `checker/` to the mini as a LaunchAgent on the current 2-hour cadence.
2. **Then** decide whether booking also moves. Its CLAUDE.md defends keeping
   booking on Cloudflare Browser Rendering for synchronous
   tap-to-immediate-result UX, and that argument still holds — the Worker stays
   as the user-facing app either way. Moving booking too is what merges the two
   `oceanFlow` implementations, but it makes a user-facing tap depend on the
   mini being up. **Decide explicitly; do not drift into it.**
3. The Worker's cron trigger and its 立即查詢 button currently
   `POST .../actions/workflows/check.yml/dispatches`. Those need a new path to
   the mini — and the mini has no inbound internet exposure by design, so this
   needs Tailscale (item 4) or an outbound-polling design. **This is the one
   hard design question in this migration; resolve it before starting.**
4. `jobstate.py` with `--max-age 9000` (2 h + grace).

### Risk

Moving a booking path for an elderly relative's medical appointments onto a
single unpatched machine with no redundancy deserves a deliberate decision, not
a default. Checking is low-stakes and should move. Booking is not.

---

## 3. `ig-photo-archiver` — already must be local; the mini makes it scheduled

Archives Instagram images via `instaloader` 4.16.

### Why it requires the mini

Its `CLAUDE.md` is unambiguous, and the reason is account safety rather than
blocking:

> The account behind this project **has already been flagged once by Instagram,
> which forced a password reset.** Caution outranks throughput here.
>
> 4. **Never run this from cloud/CI.** A datacenter IP plus these session
>    cookies is a near-certain re-flag. Local machine only.

Note the compound risk: it is not the IP alone, it is a datacenter IP *carrying
authenticated session cookies*. That combination is what Instagram treats as
automation. The mini satisfies "local machine only" while removing the need for
the MacBook to be awake.

The work is already shaped for an always-on host — `overnight.sh` and
`overnight_highlights.sh` exist for overnight runs, which currently require
leaving the MacBook on.

### What to build

1. **This is not a git repo** (`CLAUDE.md`: *"Not a git repo"*), so the usual
   "develop on the MacBook, the mini pulls" bridge does not apply. Decide the
   sync path first: `rsync` over SSH, or make it a repo. This is the first
   question, not an afterthought.
2. It wants **Python 3.14**; the mini has 3.12.16. `uv python install 3.14`
   should handle it — verify an x86_64 macOS build exists before planning on it.
3. Schedule the overnight scripts, with `--max-age` matched to their real
   cadence.
4. **Fix the fail-stop bug before scheduling it**, not after. `CLAUDE.md` flags
   `overnight.sh`: *"its `set -eu` fail-stop is defeated by `| tee` (no
   `pipefail`)"*. Unattended scheduling turns a known swallowed-error path into
   a silent one — exactly the thing THE RULE exists to forbid.
5. Preserve the pacing rules in the migration: `--max N` small, never retry in a
   loop, stop immediately on `400 feedback_required`, prefer anonymous access.
   A scheduler makes it *easier* to violate these by accident.

### Risk

Storage. Image archives grow without bound on a single disk with no redundancy.
Never let the mini hold the only copy.

---

## 4. `personal-vpn` — remote access, and a residential Canadian exit

Currently a self-hosted egress VPN: **VLESS + REALITY + Vision (Xray-core) on
TCP 443**, on Oracle Cloud (Toronto and Tokyo stacks), with sing-box clients.
IKEv2/strongSwan is GFW-blocked and abandoned.

### Why the mini matters here — two distinct things

**(a) Remote access into the home.** Different problem from what that repo
solves today. The existing project is *egress* (be in China, exit in Canada);
this is *remote access* (reach one specific machine). Tailscale provides it with
no inbound port, no DDNS despite the dynamic home IP, and it works behind CGNAT.
Full design notes already written: **`personal-vpn/docs/home-network-access.md`**.

**(b) A residential Canadian egress IP — the capability Oracle structurally
cannot provide.** The existing VPN exits from Oracle datacenter ranges. That is
fine for reaching blocked sites, and useless for anything that blocks *VPNs and
datacenters* — Canadian banking, streaming, and exactly the sorts of targets
items 1–3 above care about. `tailscale up --advertise-exit-node` on the mini
gives genuine residential egress on demand. No cloud host can.

### From mainland China

Tailscale's coordination server and DERP relays are unreliable behind the GFW,
and bare WireGuard handshakes are fingerprintable — the same wall the IKEv2
experiment hit. Layer it over the transport already proven to pass:

```
iPhone / MacBook in China
  → sing-box, VLESS + REALITY + Vision, TCP 443
    → Oracle (Tokyo or Toronto)
      → Tailscale control plane + DERP
        → mac-mini at home
```

Scope: **only Ryan's iPhone and his personal MacBook Pro** need this. Two
clients, so per-device config is acceptable.

### Blocking question, resolve first

**Does Tailscale still support macOS Monterey?** The App Store build's minimum
has moved, and the standalone variant must be checked for 12.x. Much of this
item depends on the answer, and `brew install --cask tailscale` from the
mini-setup README **cannot work** — Homebrew refuses Intel Macs outright now.
Given Homebrew already dropped Intel out from under this project mid-setup,
verify before designing around it.

### Open decisions

1. Tailscale vs. self-hosted Headscale (Tailscale is the default recommendation).
2. Exit node only, or also `--advertise-routes 192.168.1.0/24`? Routes expose
   the whole home LAN to the tailnet; the exit node does not. Prefer exit-node
   only until something concretely needs other LAN devices.
3. Tailscale SSH vs. key-based SSH.
4. Split-tunnel policy for the China clients — an exit node and a REALITY proxy
   both want to own the default route and DNS. Split tunnel is almost certainly
   right: egress stays on Oracle, only home-bound traffic crosses the tailnet.
5. **New consequence to record in that repo's burned-IP runbook:** once home
   access rides over Oracle, rotating a burned Oracle IP breaks *reaching home*,
   not just browsing.

### Related but out of scope: `china-reverse-vpn-research.md`

That document is the mirror problem — getting a *China* IP while abroad. **The
mini cannot help**; it is in Vancouver. Worth noting only because the
recommended architecture there (Option A: a trusted family member's Chinese home
broadband running `frpc`, dialing out to the existing Oracle relay) needs
*"some always-on device on that home network"* — the mini is the proof that
pattern works, on the Canadian side. It is not the device for the China side.

---

## Evaluated and *not* recommended

Keeping these here so they are not re-proposed every session.

### `cheap-flights-tracker` — the stated premise does not hold

`mac-mini-setup/CLAUDE.md` lists this as a mini candidate on the grounds that it
is *"currently a Cloudflare Worker, i.e. a datacenter IP, sweeping fares that
airlines block datacenter ranges for."*

**As actually built, that is not what it does.** Its only outbound hosts are:

```
api.resend.com      (email)
ignav.com           (flight data API)
serpapi.com         (Google Flights data API)
www.google.com
```

No browser, no Playwright/Puppeteer, no direct airline scraping. It consumes
**paid APIs designed to be called from servers** — those do not block
datacenter IPs; they authenticate by key. Moving it to the mini would gain
nothing and would trade Cloudflare's cron, D1 and uptime for a single unpatched
box.

**Revisit only if** it ever moves to scraping airline sites directly, which is
where datacenter blocks actually bite. Until then it belongs on Cloudflare, and
the claim in `mac-mini-setup/CLAUDE.md` should be corrected.

### `robofolio` — solved its GUI problem a different way

Two IBKR trading experiments on Oracle Cloud Toronto. It once had exactly the
problem the mini is good at: IB Gateway/IBC *"GUI automation hung on an
unreadable dialog on every fresh login."* It fixed that by **migrating to the
Client Portal Web API**, and reports *"session stability verified over 11 days,
including an unattended"* run.

It works. Do not move it. Keep the mini in mind only if that class of
GUI-dialog problem recurs — the mini has a real logged-in desktop that a
headless Oracle box does not.

### Cloudflare Workers serving other people — leave them

`position-lens`, `personal-finance-hub`, `lotus-registry`, `flywheel`,
`badminton-scheduler`, `career-intel`, `quirky`, `personal-site`, `typetest`.

All inbound, user-facing apps. They want edge presence, free TLS, DDoS
absorption and uptime the mini structurally cannot match. Moving any of them
here is a downgrade, not a consolidation. See "the rule" at the top.

### Low value, revisit only on a concrete need

- **`public-post-image-downloader`** — already local-only by design, but
  on-demand rather than scheduled, so always-on gains little.
- **`wechat-analysis`** — explicitly own-machine-only, but the binding
  constraint is where the iOS backups live. A storage decision, not an IP one.
- **`ai-news-digestor`** — AWS Lambda + SES, consuming RSS feeds. RSS is not
  IP-blocked, so nothing forces a move; it would only reduce AWS dependency.

---

## Order, and why

| # | Project | Why this position |
|---|---|---|
| 1 | `hk-td-queue-watcher` | Proven impossible anywhere else, and the only item with a deadline (Feb 2027). Already has `provision-mini.sh`. |
| 2 | `clinic-booking` | Biggest architectural win — deletes a duplicated browser implementation and a documented silent-failure mode. Needs the inbound-trigger question resolved first. |
| 3 | `ig-photo-archiver` | Already must be local; the mini upgrades it from "manual when you remember" to scheduled. Has a fail-stop bug to fix first. |
| 4 | `personal-vpn` | Unlocks capability rather than fixing a break, and nothing else is blocked on it. Gated on whether Tailscale supports Monterey at all. |

Item 2 has a dependency on item 4 if its trigger path needs Tailscale — check
that before assuming the order.

## Before starting any of them

Read `MAC-MINI-SETUP-STATUS.md` (here) first, specifically *Conventions for
per-project provisioning*. The two mistakes it exists to prevent:

1. A plist that says `uv` instead of an absolute path — fails **silently**.
2. A job that never calls `jobstate.py`, or calls it without `--max-age` —
   invisible to the watchdog, which is the whole point of the machine.

---

## Unplanned arrivals

Things that ended up on the box without going through the queue above. Logged
here so the roadmap does not quietly become fiction.

### `domain-tools` — migrated 2026-11-21

Never evaluated in this document, not even in "Evaluated and *not*
recommended". It arrived from a `personal-site` session that started as a
docs-consolidation task, found a dead hourly LaunchAgent on the MacBook, and
followed it here.

**Why it qualifies for the box:** it does not, on the stated rule. Nothing
about checking RDAP and whois needs a residential IP, and the job would run
perfectly well on Oracle. It is here for the *secondary* reason the machine
exists — a 24/7 cron host that is not the laptop — plus one real constraint:
its predecessor notified via `osascript display notification`, a macOS GUI
toast. That is why it was moved rather than rewritten as a Worker.

**What it is:** `com.ryanxu.domainwatch`, daily 08:15, 23 domains, notify-only.
Emails on availability changes, expiry thresholds at 90/30/7 days, and
repeated inability to check. Stdlib-only Python on `/usr/bin/python3` — no
venv and no `uv`, which sidesteps the absolute-path plist trap entirely.
85 unit tests, `provision-mini.sh` runs them before installing anything.

**What the migration taught the machine:**

1. **Cloudflare blocks `urllib`'s default User-Agent on `api.resend.com`**,
   returning 403 with `error code: 1010` in a body that `HTTPError`'s string
   discards. `hk-td-queue-watcher` never hit this because it sends via
   `requests`. Any stdlib-only job on this box that emails through Resend must
   set `User-Agent` explicitly.
2. **`RESEND_FROM` is per-job, not shared.** Copying hk-td's whole `.env` to
   avoid re-entering the API key made domain alerts arrive branded as the
   driving-test watcher. The key is shared infrastructure; the sender is
   identity. `ryanxu.dev` is verified at the domain level in Resend, so any
   local part sends.
3. **Write state only after a successful send.** Otherwise a failed email is
   recorded as delivered and the alert is lost silently — which is this
   machine's whole anti-goal.

### Sync method: rsync, not git

`CLAUDE.md` here says "git is the bridge; the mini pulls". **Neither project
actually does that.** `hk-td-queue-watcher/sync-to-mini.sh` and
`domain-tools/sync-to-mini.sh` both rsync-push from the MacBook, excluding
host-specific files (`.env`, state, logs). `domain-tools` has no git remote at
all.

The practical difference matters: nothing on the mini can be restored from a
remote, and an rsync push is a one-way overwrite. If the MacBook's copy is
lost, the mini's copy is the only one. Worth resolving — either give these
repos remotes and switch to pull, or amend `CLAUDE.md` to describe the rsync
reality.
