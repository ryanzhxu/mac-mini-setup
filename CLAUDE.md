# mac-mini-setup

Turning a second-hand Mac mini into an always-on headless home server that
every other project in `~/Developer/` can rely on.

**This project sets up the machine. It does not set up any app.** Per-project
provisioning belongs in that project's own repo (e.g.
`hk-td-queue-watcher/provision-mini.sh`). If a request here starts being
about a particular application, that is a sign it belongs elsewhere.

## The machine

Mac mini (Late 2014), A1347, `Macmini7,1`. Bought 2026-11-17, $120 CAD.

| | |
|---|---|
| CPU | Intel i5-4278U, 2.6 GHz, 2 cores / 4 threads (Haswell) |
| RAM | **8 GB — soldered, never upgradeable** |
| Storage | Samsung 860 EVO 500 GB SSD |
| Ports | HDMI, 2× **Thunderbolt 2**, 4× USB-A, gigabit ethernet, SDXC |
| **No USB-C** | A USB-C hub cannot drive it. HDMI only. |
| Network | WiFi (the modem is far from the desk) |
| OS | Monterey (12) — past Apple security support. LAN box only; not for browsing. |

Note Monterey calls it **System Preferences**, not System Settings. Guides
written for Ventura or later will name panes that do not exist here.

## Why it exists

The scarce resource is **always-on, from a residential IP, that isn't the
MacBook** — not CPU. Several projects are constrained by exactly that:

- `hk-td-queue-watcher` — Queue-it 403s datacenter IPs (verified from Oracle
  Tokyo *and* Toronto), so no cloud host can run it at all.
- `ig-photo-archiver` — its own CLAUDE.md: *"Never run this from cloud/CI…
  Local machine only."*
- `cheap-flights-tracker` — currently a Cloudflare Worker, i.e. a datacenter
  IP, sweeping fares that airlines block datacenter ranges for.

Secondary: 24/7 cron host, file server, Tailscale exit node giving a
**residential Canadian IP on demand** — something the Oracle boxes
structurally cannot provide.

## Two facts that drive most of the decisions

1. **FileVault and automatic login are mutually exclusive**, and automatic
   login is what lets the box resume after a power cut. With FileVault on, a
   reboot halts at a pre-boot unlock screen where macOS is not running: no
   network, no SSH, no screen sharing. For a headless machine that means
   carrying a monitor to it. **FileVault stays off.**
2. **LaunchAgents only run inside a logged-in user session.** Without
   automatic login, a reboot leaves every scheduled job silently stopped —
   and a stopped job looks exactly like a working one, because both are
   silent. (LaunchDaemons avoid this but have no GUI session, which browser
   automation needs.)

## THE RULE for anything scheduled on this box

**A job that cannot tell you it is broken does not get scheduled.** Four
states, and the fourth is the one everyone forgets:

| State | Required behaviour |
|---|---|
| Ran, found nothing | Silence + one log line |
| Ran, found something | Notify |
| Ran, failed | Count it; notify only if it persists |
| **Did not run at all** | **A heartbeat must notice — nothing else will** |

Shared convention: every job writes `~/.jobstate/<name>.json` with
`last_success`, `last_failure`, `consecutive_failures`, `note`. One hourly
watchdog reads them all and emails if any heartbeat is stale. It also scans
`~/Library/LaunchAgents/com.ryanxu.*.plist` against `launchctl` directly, so a
job that was never bootstrapped — and so never got the chance to write a
state file at all — doesn't read as "doesn't exist yet."

Also: deduplicate notifications (a permanent failure must send a few emails,
not one per run), rotate logs, and **never let "could not look" produce the
same output as "looked and found nothing."**

**The watchdog itself runs on this box, so it shares the box's fate** — a
power cut or dead NIC silences the watchdog and its alert together. That one
gap is closed from outside by **healthchecks.io**: every scheduled job pings
`hc-ping.sh` with `start` and then its exit code, and the watchdog pings the
`watchdog` check hourly. If the mini stops, the pings stop, and a service in
an entirely different failure domain says so.

Note the one subtlety, encoded in `watchdog.py`: the watchdog pings `0` even
when it exits `1`. Exit 1 means it FOUND problems, which is the watchdog
working — pinging the real code would report the messenger as broken every
time a job went stale. Only a crash is a failure of the watchdog.

Retired 2026-12-01: `oracle-heartbeat.sh` and `com.ryanxu.oracle-heartbeat`
did this job by pinging an Oracle box every 5 minutes, which then alerted via
ntfy. healthchecks.io does the same thing without a second box to maintain,
and proved itself over a day before the old path was removed. The receiver
side still exists in `personal-vpn` (`ansible/heartbeat-receiver.yml`) and is
now unused.

## Working with it

It is a **runtime, not a workstation**. Develop on the MacBook; the mini
receives. Claude normally runs on the MacBook and reaches the mini
per-command over SSH.

**The transport is rsync, not git** — `hk-td-queue-watcher/sync-to-mini.sh`
and `domain-tools/sync-to-mini.sh` both push from the MacBook, excluding
host-specific files (`.env`, state, logs). Earlier wording here said "git is
the bridge; the mini pulls", which no project on the box has ever done.
Consequence worth knowing: nothing here can be restored from a remote, and a
push is a one-way overwrite, so the MacBook's copy is the only backup. Installing Claude Code *on* the mini is a last
resort for problems that only reproduce there.

```bash
ssh mini                       # after setup-mini.sh and an ~/.ssh/config entry
ssh mini "tail -40 some.log"
```

## See also

- `MAC-MINI-PROJECT-ROADMAP.md` (here) — **the work queue.** Which projects
  move onto the mini, in what order, the quoted evidence for why each needs it,
  and which ones were evaluated and rejected.
- `MAC-MINI-SETUP-STATUS.md` (here) — machine state, and the conventions
  per-project provisioning must honour.
- `MAC-MINI-HOME-SERVER.md` (here) — the longer reference: services to
  run, Tailscale, SMB/Time Machine, what not to put on it.
- `~/Developer/ORACLE-CLOUD-ACCOUNTS.md` — cloud capacity, for the things
  that *can* live off-premises.
