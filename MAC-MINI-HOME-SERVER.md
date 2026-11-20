# Mac mini — always-on home server

Reference for Claude/other agents working on any project in `~/Developer/`.
Companion to `ORACLE-CLOUD-ACCOUNTS.md`: that one covers cloud capacity,
this one covers the box at home. Written 2026-11-16, before pickup.

## What this machine is for

The scarce resource is **always-on, from a residential IP, that isn't the
MacBook.** Not CPU. Several projects are quietly constrained by it:

- `hk-td-queue-watcher` — Queue-it 403s datacenter IPs (verified from Oracle
  Tokyo *and* Toronto), so no cloud host can run it at all.
- `ig-photo-archiver` — its own CLAUDE.md: *"Never run this from cloud/CI. A
  datacenter IP plus these session cookies is a near-certain re-flag. Local
  machine only."*
- `cheap-flights-tracker` — currently a Cloudflare Worker, i.e. a datacenter
  IP, sweeping CX fares including the Feb window. Airlines block datacenter
  ranges the same way; a residential fallback is cheap insurance.

Secondary: it is a 24/7 cron host, a file server, and a VPN exit node.

## Hardware

Mac mini (Late 2014), A1347, `Macmini7,1`. Bought 2026-11-17 for **$120 CAD**.

| | |
|---|---|
| CPU | Intel i5-4278U, 2.6 GHz, 2 cores / 4 threads (Haswell) |
| RAM | **8 GB — soldered, never upgradeable** |
| Storage | Samsung 860 EVO 500 GB SSD (already fitted by the seller) |
| Ports | HDMI, 2× **Thunderbolt 2** (Mini DisplayPort shape), 4× USB-A, gigabit ethernet, SDXC |
| **No USB-C** | The Dell USB-C hub cannot drive it. HDMI only, for the one time a screen is needed. |
| Power | ~12 W idle |
| OS | Monterey (12) — past Apple security support. Fine for a LAN box making outbound requests; do not use it for browsing. |

Why this over a Raspberry Pi 4: a *new* Pi 4 4 GB is $135–190 bare board,
~$220 as a kit. The mini is half the price with 2× the RAM, a real SSD, and
roughly 2× the throughput. The Pi wins only on size and ~8 W of power.

## First-boot checklist

Needs a screen and keyboard **once**, for about ten minutes. HDMI to a
monitor; the Logitech USB-dongle keyboard works in Setup Assistant.

1. **Skip the Apple ID.** The box needs none, and not signing in avoids ever
   re-introducing an Activation Lock.
2. **Join the WiFi** (the modem is far from the desk, so ethernet isn't
   practical). Do this at home, not at the seller's.
3. **System Settings → General → Sharing → Remote Login (SSH) = ON.** This is
   the switch that makes everything below possible. Without it the box needs
   a keyboard every time.
4. Power behaviour — a sleeping mini runs nothing:
   ```bash
   sudo pmset -a sleep 0 displaysleep 10 disksleep 0
   sudo pmset -a autorestart 1       # come back after a power cut
   sudo pmset -a womp 1              # wake for network access
   ```
5. Give it a **DHCP reservation** in the router so its address is stable.
6. Then unplug the screen and keyboard. Never needed again.

## How you work with it

**The mental model: it is a _runtime_, not a workstation.** You develop on
the MacBook; the mini runs what git gives it. Keeping those separate is what
makes a headless box pleasant instead of annoying.

Three modes, in order of how often they are used:

1. **git as the bridge (~90%).** Develop on the MacBook with full tooling,
   commit, push. The mini pulls. Nothing special is needed on the mini and
   no agent runs there.
   ```bash
   ssh mini "cd ~/Developer/<project> && git pull && ./.venv/bin/pip install -qr requirements.txt"
   ```
2. **SSH for operations.** Claude runs on the MacBook and reaches the mini
   per-command — reading logs, checking state, restarting a job. This is the
   normal way to diagnose "why did it miss a run last night".
   ```bash
   ssh mini "tail -40 ~/Developer/hk-td-queue-watcher/check.log"
   ```
3. **Claude Code installed on the mini (rare).** Only when a problem exists
   *only* on that machine and SSH round-trips are too clumsy. Needs its own
   install and auth. Don't bother until something demands it.

Set up once, from the MacBook:

```bash
ssh-copy-id ryan@<mini>.local          # passwordless login
cat >> ~/.ssh/config <<'EOF'
Host mini
    HostName <mini>.local
    User ryan
EOF
```

## Services to run on it

### 1. `hk-td-queue-watcher` — the reason it was bought

Already built and merged. `provision-mini.sh` in that repo does the whole
install: Homebrew, Python, Chrome (the channel `TD_BROWSER_CHANNEL` pins),
venv, both launchd jobs with the repo path rewritten for this host.

Remember to **move the data across and stop the MacBook's jobs**, or two
hosts poll TD and the survival dataset splits in half:

```bash
scp state.json history.jsonl mini:~/Developer/hk-td-queue-watcher/
launchctl unload ~/Library/LaunchAgents/com.ryanxu.hktd-{watcher,check}.plist   # on the MacBook
```

### 2. Home VPN — Tailscale

**Goal:** reach home from anywhere, and optionally route all traffic through
the house so you appear on your own residential Canadian IP.

Use **Tailscale**, not hand-rolled WireGuard. It needs no port forwarding, no
static IP and no dynamic DNS — all of which are fragile on a home connection
that renumbers. (`personal-vpn`'s WireGuard-on-Oracle setup stays as it is;
this is complementary, not a replacement.)

```bash
brew install --cask tailscale
sudo tailscale up --advertise-exit-node --ssh
```

Then approve the exit node in the Tailscale admin console, install the client
on phone and laptop, and select the mini as exit node when you want your
traffic to come out of your living room.

What that buys:

- Reach the mini from anywhere without exposing anything to the internet.
- A **residential Canadian IP on demand** — banking, CRA, streaming, and
  anything that distrusts datacenter ranges. This is the thing the Oracle
  boxes structurally cannot give you.
- Tailscale SSH, so `ssh mini` works from outside the house too.

**Travelling behind a national firewall — out of scope for now.** If it
becomes relevant later: `Headscale` is a real self-hosted Tailscale control
server, but self-hosting the control plane does not help, because the thing
that gets blocked is the WireGuard data plane. The fix is to run Tailscale
*over* an obfuscated transport — `personal-vpn` already has the right one
(VLESS + REALITY on TCP 443 via Xray). See `china-reverse-vpn-research.md`.
Not a concern for normal use.

Note this does **not** help the watcher: the watcher runs *on* the mini and
is already residential. The exit node is for you, not for it.

### 3. Shared SSD as a network drive — yes

macOS has this built in. System Settings → General → Sharing → **File
Sharing** on, add a folder, set permissions.

From the MacBook: Finder → ⌘K → `smb://mini.local`.

It can also be a **Time Machine destination** — right-click the shared folder
in File Sharing → Advanced → *Share as a Time Machine backup destination*.

~400 GB free after the OS. Three rules:

- **Never expose SMB to the internet.** Over the LAN, or over Tailscale. Not
  port-forwarded.
- **It is one disk with no redundancy, so it is not a backup.** Don't let it
  hold the only copy of anything. It is a second-hand 2014 machine with an
  SSD of unknown write history.
- Fine for: Time Machine, `ig-photo-archiver` downloads, ADS-B/transit
  captures, scratch datasets.

### 4. Other jobs worth moving here

- `ig-photo-archiver` — frees the MacBook from two-hour overnight runs, and
  satisfies that project's own local-machine-only rule.
- `flight-tracker`, `vancouver-bus-map` — continuous ingestion where a gap is
  permanent. You cannot backfill Tuesday.
- `ai-news-digestor`, `cheap-flights-tracker` — scheduled jobs that currently
  depend on a laptop being open or a datacenter IP being tolerated.

## THE RULE: a job that cannot tell you it is broken does not get scheduled

This box lives in a corner and nobody looks at it. That makes observability
a precondition, not a nice-to-have. **Every scheduled job on this machine
must satisfy all four rows below before it is loaded into launchd.**

| State | Required behaviour |
|---|---|
| Ran, found nothing | Silence. One timestamped log line. |
| Ran, found something | Notify. |
| Ran, but failed | Count it. Notify only if it persists — one failure is weather. |
| **Did not run at all** | **A heartbeat must notice. Nothing else will.** |

The fourth row is the one everyone forgets, and it is the one that costs
real money. "No email because nothing was available" and "no email because
the job has been dead for three weeks" are identical from the inbox. The
`hk-td-queue-watcher` rebuild existed precisely because a system reported
"nothing found" while it was not actually looking — do not reintroduce that
shape anywhere else on this box.

Two more rules that fall out of running unattended:

- **Deduplicate notifications.** A permanent failure must produce a few
  emails, not one per run. The watcher learned this the hard way: an
  undeduplicated format alarm at 20-minute cadence is 72 emails a day, and a
  channel you start ignoring is a channel that has failed.
- **Distinguish "could not look" from "looked and found nothing."** They
  must never produce the same output. This is the single most important
  invariant on this machine.

### The shared convention

Rather than each project reinventing it, every job on this box writes:

```
~/.jobstate/<job-name>.json
  { "last_success": "<ISO8601, tz-aware>",
    "last_failure": "<ISO8601 or null>",
    "consecutive_failures": <int>,
    "note": "<one line, human-readable>" }
```

A single hourly watchdog reads every file in that directory and emails if
any job's `last_success` is older than that job's declared interval times a
tolerance. That is one dead-man's switch covering everything, instead of
each project growing its own and one of them silently lacking it.

`hk-td-queue-watcher` already implements this shape internally (`state.py`,
`check.py`'s `_record_success` / `_record_failure`, `HEARTBEAT_HOURS`); the
convention above is that logic generalised. It is also the natural core of
the shared watcher harness that `cheap-flights-tracker`, `clinic-booking`
and the badminton court watcher all want — four projects that are the same
program with a different parser.

### Logging

- Timestamped lines, to a file launchd owns via `StandardOutPath`.
- **Rotate.** Both `run-check.sh` and `run-watcher.sh` truncate their log to
  the last 1 MB once it passes 5 MB — a `wc -c` / `tail -c` pair, no
  logrotate, no dependency. Copy that.
- Log enough to reconstruct a bad night. The watcher logs every queue poll;
  that volume is why rotation is mandatory, but a loop with no diagnostics
  is a loop you cannot debug remotely.

### Already in place

- Watcher heartbeat: emails if no check succeeds for 3 hours.
- Logs truncate at 5 MB; artifacts prune after 7 days — it cannot fill the
  disk.
- `autorestart 1` brings it back after a power cut.
- Occasional spot check: `ssh mini "uptime; df -h /"`.

## What not to put on it

- **LLM training or inference.** Intel Haswell, 8 GB soldered, no GPU, and
  MLX is Apple-Silicon-only. Use the Oracle Ampere box (see
  `~/Desktop/ollama-on-oracle.md`) or rent a GPU.
- **Identity documents / secrets the running code doesn't need.** The TD
  watcher is research-only and never uploads anything; giving automation
  access to a passport scan grants a capability the design forbids it from
  using. Password manager, not `.env`.
- **Anything whose only copy it would hold.** See the no-redundancy note.
- **Web browsing.** Monterey is out of security support.

## Open questions

- Does the WiFi signal reach wherever it ends up? Powerline is the cheap fix
  if not. Ethernet is still preferable if the modem ever moves closer.
- Is Chrome still supported on Monterey when it next updates? If it is
  dropped, switch `TD_BROWSER_CHANNEL` to Playwright's bundled Chromium —
  which is exactly why that setting exists.
