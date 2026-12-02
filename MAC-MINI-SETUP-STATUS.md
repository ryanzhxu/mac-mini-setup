# Mac mini — setup status

**Live status of the physical setup of the Mac mini home server.** Updated as
setup progresses so any session (this one, `hk-td-queue-watcher`, future ones)
can tell where things stand without re-deriving it.

- **Work queue: `MAC-MINI-PROJECT-ROADMAP.md`** (here) — which projects move
  onto the mini, in what order, and the evidence for why each one needs it.
  Start there when picking up new work.
- Runbook: `README.md` (here) (Parts 1–5)
- Machine facts and the constraints behind the decisions: `CLAUDE.md` (here)
- Longer reference: `MAC-MINI-HOME-SERVER.md` (here)

**Last updated:** 2026-11-21

---

## Current state: machine setup COMPLETE and proven headless-ready

**The reboot test passed 2026-11-17 22:56.** After `sudo shutdown -r now` the
machine came back in under a minute with no human involvement, and critically
`stat -f %Su /dev/console` returned `ryan` on a 24-second-old boot — it reached
a **logged-in GUI session** by itself, not merely the network. That is the
prerequisite for LaunchAgents running and for browser automation having a
session to draw into. Steps 17 and 20 are proven, not assumed.

Remaining: unplug the monitor. The watchdog has been live since 2026-11-17
23:31 and is now carrying six jobs — see the table under *Next work* below.

| | |
|---|---|
| Hostname | `mac-mini` / `mac-mini.local` |
| LAN IP | `192.168.1.168` (DHCP, WiFi) |
| Account | `ryan` (note: MacBook's account is `ryan.xu` — they differ on purpose) |
| macOS | 12.7.6, build 21H1320 — the final Monterey release |
| Hardware | `Macmini7,1`, Late 2014, x86_64, 8 GB, 466 GB SSD (443 GB free) |
| SSH from MacBook | `ssh mini` — key `~/.ssh/mini-ed25519`, no passphrase |

### Done

- [x] Part 1 — Setup Assistant: Apple ID skipped, Location Services off,
      Analytics off, Siri off, **FileVault declined**
- [x] macOS updated to 12.7.6 + Safari 17.6 (done before Part 2, so that the
      Command Line Tools install wouldn't be invalidated by an OS update)
- [x] Part 2 — Sharing: `ComputerName` = `mac-mini`, **Remote Login** on,
      **Screen Sharing** on
- [x] Part 2 — Users & Groups: **Automatic login = `ryan`** (verified:
      `defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser`)
- [x] Dedicated ed25519 key generated and installed; `Host mini` block added to
      `~/.ssh/config` with `IdentitiesOnly yes`
- [x] Passwordless SSH verified under `BatchMode=yes`

- [x] Command Line Tools installed (~7.5 min) — `clang` 14.0.0, package
      `com.apple.pkg.CLTools_Executables` 14.2.0.0.1.1668646533

- [x] `./setup-mini.sh ryan@mac-mini.local` — clean run. `HostName` now set
      (all three `scutil` names agree), `sleep 0` / `disksleep 0` /
      `autorestart 1` / `womp 1`, `uv 0.13.9`, Python 3.12.16, `~/.jobstate`

- [x] `HostName` fixed (folded into the `setup-mini.sh` patch)
- [x] **Part 4 step 27: reboot test — PASSED.** Unattended return to a
      logged-in console session; full audit in the log below.

### Pending
- [ ] Unplug HDMI + USB dongle

## Watchdog — LIVE since 2026-11-17 23:31

`./install-watchdog.sh` deployed `~/bin/watchdog.py` and `~/bin/jobstate.py`
plus the hourly LaunchAgent `com.ryanxu.watchdog` (`runs = 1`, `last exit code
= 0`, `run interval = 3600`, `RunAtLoad` confirmed firing). Logs to
`~/Library/Logs/mac-mini-watchdog.log`, rotating at 1 MiB keeping 3.

**LIVE as of 2026-11-17 23:31.** Mails from and to `ryanxu.dev@gmail.com` via
`smtp.gmail.com:587`, credential in `~/.config/mac-mini-watchdog/credentials.json`
(mode 600, holds both address and password; not the Keychain — see below).

Proven end to end against the real mail path, not just unit-tested:

| Rehearsal | Result |
|---|---|
| `--test-email` | sent |
| Job backdated 4h past a 1h `max-age` | emailed *"no failure recorded either, so it likely DID NOT RUN"* |
| Canary removed | emailed `1 recovered` |
| `--digest-now` | emailed `weekly status: all clear` |

**Outstanding: the app password used to prove this was exposed in a chat
transcript and must be revoked and replaced.** Revoke at
<https://myaccount.google.com/apppasswords>, generate a new one, and write it
without it passing through anything:

```sh
printf 'app password: '; stty -echo; read -r PW; stty echo; printf '\n'
ssh mini "umask 077; cat > ~/.config/mac-mini-watchdog/credentials.json" <<JSON
{"address": "ryanxu.dev@gmail.com", "password": "$PW"}
JSON
unset PW
ssh mini '/usr/bin/python3 ~/bin/watchdog.py --test-email'
```

Note an app password grants **full mail access** to that account (IMAP read, not
just SMTP send) — there is no send-only scope. Acceptable here because the mini
has no inbound exposure, but it is a real secret. A throwaway sender-only
account would be the tighter design if that ever matters.

Behaviour, mapped to THE RULE's four states: silence + one log line for a clean
run; failures counted and escalated only at 3 consecutive; **stale heartbeat
emailed**, which is the fourth state; an unparseable state file treated as a
problem rather than ignored; recoveries announced so a vanishing alert is never
ambiguous; repeat alerts rate-limited to one per 12 h so a permanent failure
cannot train Ryan to ignore it. A weekly ~09:00 Monday digest is the
watchdog's own heartbeat — it cannot report its own death, so the digest's
*absence* is the signal. (Changed from daily to weekly 2026-11-19, on Ryan's
decision — daily was too noisy once the digest reported something to look at
every time, not just "all clear".)

Verified before deployment against a sandboxed `$HOME`: healthy job, stale job
with no failure recorded (correctly reported as "likely DID NOT RUN"), malformed
JSON, wrong-type JSON, below-threshold failures not alerting, at-threshold
failures alerting, recovery, and the digest.

### LaunchAgent auto-discovery — DONE 2026-11-19

`watchdog.py` now also scans `~/Library/LaunchAgents/com.ryanxu.*.plist`
against `launchctl` directly, independent of `~/.jobstate`. Closes the case
where a job's LaunchAgent was never bootstrapped (or died after a crash) and
so never got the chance to write a state file — previously indistinguishable
from "that job doesn't exist yet." Redeployed via `./install-watchdog.sh`;
confirmed 0 problems against the 4 agents currently installed.

### External heartbeat — healthchecks.io, since 2026-12-01

Closes the one gap nothing above can see: the watchdog runs ON this box, so a
power cut, dead NIC, or full disk kills the watchdog and its alert together.

Every scheduled job reports to healthchecks.io through `~/bin/hc-ping.sh`:
`start` before the run, then the exit code after it. That pair also separates
a run that HUNG from one that never began, which `~/.jobstate` cannot express
— a hung job writes neither success nor failure and simply ages.

The watchdog pings the `watchdog` check hourly, and that is the signal that
replaces the old Oracle path. Note it pings `0` even when the process exits
`1`: exit 1 means problems were FOUND, which is the watchdog working.

Ten checks, free tier (limit 20). Tier 1: `hktd-check`, `hktd-watcher`,
`domainwatch`, `cheap-flights-tracker`, `watchdog`. The two `pass10x-cloud`
checks are paused until that Worker is wired.

**Verified:** seven of seven wired checks reported `up` unprompted over the
first full day, including `cheap-flights-tracker` — a Cloudflare Worker the
mac-mini watchdog structurally cannot see, since `~/.jobstate` exists only
here.

**Retired 2026-12-01:** `oracle-heartbeat.sh`, `install-oracle-heartbeat.sh`
and `com.ryanxu.oracle-heartbeat` (5-minute ping to `personal-vpn`'s Toronto
Oracle box, which alerted via ntfy.sh). healthchecks.io does the same job
without a second box, and removes the known coupling that made the old path
fragile: the Oracle IP is ephemeral, so every `terraform apply -replace` left
the heartbeat pointing at a dead host until the installer was re-run.

The receiver still exists unused in `personal-vpn`
(`ansible/heartbeat-receiver.yml`), and the ntfy topic
<https://ntfy.sh/mini-hb-2f2b1a626d714e07b03046c746ead68d> will simply go
quiet. Removing the receiver is a separate decision in that repo.

## Tailscale — confirmed LIVE 2026-11-21

The mini is on the tailnet as `mac-mini.tail063904.ts.net` (`100.75.110.67`).
Verified today from a MacBook joining the same tailnet for the first time:
`ping mac-mini.tail063904.ts.net` and `ssh ryan@mac-mini.tail063904.ts.net`
both succeed over Tailscale, independent of LAN/mDNS. (How it originally got
installed on the mini — given the `brew`-on-Intel blocker noted below — isn't
recorded; it predates this confirmation.) `~/Developer/personal-vpn` has the
full remote-access design in `docs/home-network-access.md`; that doc's
"not built" status line is now out of date for Capability 1.

## Next work, in priority order

1. ~~**Store the SMTP app password.** Until then the watchdog is mute.~~
   **Done, and this line was stale.** `~/.config/mac-mini-watchdog/credentials.json`
   exists, mode `600`, dated 2026-11-17 23:31. Verified 2026-11-21 by calling
   `read_jobs()` and `launchagent_health()` directly: both return empty
   problem lists, so the watchdog reads all five job state files, sees all six
   LaunchAgents as loaded, and is not mute.
2. **Per-project provisioning**, from each project's own session.
   `hk-td-queue-watcher` and `domain-tools` are both done; the roadmap lists
   what remains. Note the LaunchAgent `PATH` convention above before writing
   any plist.

### Jobs installed on the box (as of 2026-11-21)

All confirmed `loaded`, all reporting to `~/.jobstate/`:

| Label | Cadence | `--max-age` | Project |
|---|---|---|---|
| `com.ryanxu.watchdog` | hourly | — | `mac-mini-setup` |
| `com.ryanxu.hktd-check` | 20 min | 1800 | `hk-td-queue-watcher` |
| `com.ryanxu.hktd-watcher` | daily | 100000 | `hk-td-queue-watcher` |
| `com.ryanxu.hktd-report` | daily | 100000 | `hk-td-queue-watcher` |
| `com.ryanxu.domainwatch` | daily 08:15 | 108000 | `domain-tools` |

---

## Verified final state (post-reboot, 2026-11-17 22:56)

| Setting | Value | Why it matters |
|---|---|---|
| `sleep` | `0` | a sleeping box runs no jobs |
| `disksleep` | `0` | — |
| `autorestart` | `1` | **restarts itself after a power cut** |
| `womp` | `1` | wakes for network access |
| `displaysleep` | `10` | irrelevant headless; harmless |
| FileVault | Off | no pre-boot unlock screen to strand a headless box |
| `autoLoginUser` | `ryan` | LaunchAgents need a logged-in session |
| console owner | `ryan` | **confirmed post-reboot — the session really exists** |

---

## Conventions for per-project provisioning

**Python lives under `uv`, not a package manager.** There is no Homebrew on this
machine and there never will be (see below).

```
uv                 /Users/ryan/.local/bin/uv                     (0.13.9)
python3.12         /Users/ryan/.local/share/uv/python/cpython-3.12-macos-x86_64-none/bin/python3.12
git                /usr/bin/git                                  (2.37.1, from CLT)
```

**`~/.zshenv` exports `~/.local/bin`, but that does NOT help LaunchAgents.**
launchd does not read shell profiles — it executes `ProgramArguments` directly
with its own minimal `PATH` (`/usr/bin:/bin:/usr/sbin:/sbin`). So:

- `ssh mini 'uv run ...'` works (verified).
- A LaunchAgent plist **must** use the absolute path `/Users/ryan/.local/bin/uv`,
  or wrap the command as `zsh -lc '...'`.

A plist that just says `uv` will fail with "no such file or directory" and, if
nothing is watching, will fail *silently* — precisely the fourth state in THE
RULE. Per-project provisioning scripts should assume absolute paths.

## Known issues

**BLOCKER: Homebrew cannot be installed on this machine, by design.** Homebrew
7.0.0 (2026-09-13) demoted Intel Macs to Tier 3, Homebrew retired its Intel
build machines in 2026-08, and `install.sh` now hard-aborts on x86_64 with
`Homebrew on macOS is only supported on Apple Silicon processors!` — there is no
override flag. Homebrew will remove the ability to run on Intel in or after
2027-09. So `setup-mini.sh` step 6 and README Part 5's
`brew install --cask tailscale` are both dead on this hardware. The failed run
left nothing behind (no `/usr/local/Homebrew`, no `/opt/homebrew`).

What Command Line Tools already provide, making most of step 6 unnecessary:

| Tool | Version | Source |
|---|---|---|
| `git` | 2.37.1 (Apple Git-137.1) | CLT |
| `python3` | 3.9.6 | CLT |
| `node` | absent | — |

**Resolved 2026-11-17:** `setup-mini.sh` step 6 now installs `uv` instead of
Homebrew, reports the CLT-provided `git`, exports `~/.local/bin` in `~/.zshenv`
so scheduled jobs can find `uv`, and installs Python 3.12 via `uv python
install`. The `:53` hostname check now tests all three `scutil` names. Original
reasoning below.

Plan: drop the package manager; use `uv` for Python
version management (single static binary, has x86_64 macOS builds, no ports
tree). MacPorts is the fallback — it is what Homebrew now points Intel users to
and still ships Monterey x86_64 binaries — but it wants `sudo` per install and a
second tree to maintain, so add it only when something needs a non-Python native
tool.

**`setup-mini.sh:53` idempotency check is too narrow.** It tests only
`ComputerName` and skips a block that sets three values, so because
`ComputerName` was set by hand in the Sharing pane, `HostName` was never set —
`hostname` still returns `Ryans-Mac-mini.local` while the script reports
`✓ already mac-mini`. Cosmetic in effect, but the check reports success for a
state it did not achieve. Fix pending Ryan's go-ahead.

---

## Constraints discovered during setup, for later sessions

- **Monterey 12.7.6 is terminal.** Apple ended Monterey security support on
  2024-09-16. No further macOS updates will ever arrive for this hardware
  (Ventura dropped the 2014 mini). Reinforces the existing rule: LAN box only,
  never used for browsing. Leave *Software Update → Advanced → Install Security
  Responses and system files* ticked — XProtect definitions still ship and need
  no reboot.
- **Chrome 150 is the last Chrome version supporting Monterey.** This
  permanently pins the browser version available for any browser automation on
  this box — relevant to `hk-td-queue-watcher`. That project's own session owns
  the decision; recorded here so it isn't discovered the hard way.
- **WiFi latency to the mini is 33–117 ms with high variance** (ping, 2026-11-17),
  normal for WiFi power saving but ~100× worse than ethernet. Fine for cron
  jobs and SSH; worth remembering before blaming a job for being slow.
- **The mini's HDMI needs the monitor's second HDMI input** in Ryan's setup —
  the first port showed no signal. If a future session has someone reattach a
  monitor and see a black screen, try the other input before suspecting the Mac.
- **Account names differ by design:** MacBook is `ryan.xu`, mini is `ryan`.
  Anything hardcoding `/Users/ryan.xu` will break on the mini. Both
  `setup-mini.sh` and `hk-td-queue-watcher/provision-mini.sh` are already
  username-agnostic (`$HOME`, `$REPO`, derived `REMOTE_USER`); keep it that way.

---

## What this machine can and cannot do

Asked and answered 2026-11-17, recorded so it isn't re-litigated:

- **Remote access into the home: yes — Tailscale.** Note this is a *different
  thing* from `personal-vpn`. That project is an **egress** VPN (be in China,
  exit in Canada). This is **remote access** (reach a specific machine). The mini
  on a tailnet gets a stable `100.x` address with no port forwarding, no DDNS,
  and works behind CGNAT. `--advertise-exit-node` additionally makes it a
  residential-Canadian-IP egress — the capability the Oracle boxes structurally
  cannot provide, and the whole reason `hk-td-queue-watcher` needs this machine.
- **Reaching the SSD from outside: yes**, over Tailscale — `scp`/`rsync`/`sftp`,
  or SMB File Sharing mounted over the tailnet. Never port-forward SMB. Standing
  caveat: one disk, no redundancy; storage, not backup; never the only copy.
- **Never port-forward SSH to this box.** Monterey is past security support.
  Tailscale only.
- **ML training: no.** i5-4278U is 2 cores / 4 threads (Haswell, 2014), 8 GB
  soldered, integrated Iris 5100. No CUDA, and PyTorch's MPS backend requires
  Apple Silicon, so Intel integrated graphics get nothing — CPU-only on 2 cores.
  PyTorch also stopped shipping macOS x86_64 wheels after 2.2, so the software
  support is lapsing too. Small quantized inference (1–3B Q4, llama.cpp) is
  technically possible at a few tokens/sec; training or fine-tuning is not
  realistic. The MacBook (M4 Pro, 24 GB unified, MLX) is better on every axis.
- **Pooling the mini's RAM/CPU into the MacBook: not possible.** 8 GB + 24 GB
  does not become 32 GB. RAM is ~80 ns away over a memory bus; the mini measured
  33–117 **ms** away over WiFi — a factor of roughly a million. The mini is also
  slower per-core than an M4 Pro, so offloading compute to it makes work slower,
  not faster. What works is moving *whole workloads* where always-on matters and
  latency doesn't. Restating the project premise: the mini doesn't make the
  laptop bigger, it makes the laptop **closable**.
- **Reaching home from mainland China: yes, but layered.** Tailscale's control
  plane and DERP relays are unreliable behind the GFW, and bare WireGuard
  handshakes are fingerprintable and blocked — the same wall `personal-vpn`'s
  IKEv2 experiment hit. The working shape stacks the existing transport:
  `China client → sing-box/REALITY (TCP 443) → Oracle → Tailscale → mini`.
  Bring up REALITY first; Tailscale rides inside it, so the GFW only sees
  REALITY traffic, which is already proven to pass. Costs: two tunnels of
  latency on a ~200 ms baseline, and if the Oracle IP is burned the route home
  dies with it (covered by that repo's `apply -replace` runbook). **Design and
  implementation belong in `personal-vpn`'s own session, not this repo.**

## Log

**2026-11-17** — Unboxed and powered on. No video at first: wrong monitor input,
resolved by using the monitor's second HDMI port. Setup Assistant completed with
FileVault declined and no Apple ID. Updated to 12.7.6 before configuring
anything, to avoid the OS update invalidating Command Line Tools later. Sharing
and automatic login set. Dedicated ed25519 key installed, passwordless SSH
confirmed, machine state audited. CLT install started.

**2026-11-17 (cont.)** — CLT installed in ~7.5 min. Homebrew install failed:
its installer now refuses Intel outright. Patched `setup-mini.sh` to drop
Homebrew for `uv`, and to check all three hostname values instead of one. Also
found a flood of SSH password prompts during the first run — cause was the
`~/.ssh/config` block matching only `Host mini` while the script connects as
`ryan@mac-mini.local`, so SSH ignored the block, fell back to `id_rsa`, and
re-authenticated on every call. Fixed by broadening the host pattern and adding
`ControlMaster`/`ControlPersist`. Second run clean. Caught one more lying check:
`uv python list --only-installed` also reports CLT's system Python 3.9.6, so the
3.12 install was skipped while the script reported success — replaced with an
unconditional idempotent install plus a `uv python find 3.12` proof.

**2026-11-17 22:56** — **Reboot test passed.** Machine returned unattended with
`console owner: ryan` on a 24-second-old boot. Machine setup is complete.

**2026-11-21** — Tailscale confirmed live on the mini. A MacBook joining the
same tailnet for the first time reached it at `mac-mini.tail063904.ts.net`
(ping + SSH both verified). Separately, that MacBook's own Tailscale install
hit a real bug (standalone-pkg build's `tssentineld` helper daemon never
registered with macOS Background Task Management, even after a full
`sfltool resetbtm`); switching to the Mac App Store build of Tailscale on the
MacBook resolved it. Worth knowing if the mini's own Tailscale ever needs
reinstalling.

**2026-11-21 (cont.)** — **`domain-tools` provisioned and live.**
`com.ryanxu.domainwatch`, daily 08:15, notify-only. Second per-project
migration onto the box, and the first that was never in the roadmap — see
"Unplanned arrivals" there for why it qualified.

Three things it proved about this machine, beyond its own job:

- **The watchdog is not mute.** The "store the SMTP app password" item above
  had been stale since 2026-11-17: the credentials file was already in place.
  Confirmed by importing `watchdog.py` and calling `read_jobs()` and
  `launchagent_health()` directly — all five state files read, all six
  LaunchAgents seen as loaded, both problem lists empty.
- **Cloudflare blocks `urllib`'s default User-Agent on `api.resend.com`,**
  403 with `error code: 1010` in a response body that `HTTPError`'s string
  throws away. The first live run checked all 23 domains correctly and then
  could not email, reporting only "403 Forbidden". Any stdlib-only job here
  that mails via Resend must set `User-Agent` explicitly; `hk-td` is immune
  only because it uses `requests`.
- **A stdlib-only job avoids the plist path trap entirely.** No venv, no
  `uv`, `ProgramArguments` points at a shell script and the script calls
  `/usr/bin/python3`. Contract 2 in the roadmap stops being a risk rather
  than being carefully obeyed. Worth preferring where a project's
  dependencies allow it — this one needed nothing beyond the standard
  library and `/usr/bin/whois`.
