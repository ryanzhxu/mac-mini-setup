# Mac mini — setup runbook

From sealed box to "HDMI unplugged, controlled entirely from the MacBook."

**Manual work is Part 1 and three clicks in Part 2. Part 3 is one command.**

Nothing before SSH exists can be automated: Setup Assistant has no user
account, no network and no sshd, so there is no target to send a script to.
(Apple's answer for that case is MDM enrolment via Apple Business Manager —
far heavier than fifteen minutes of clicking.)

---

## Part 1 — Setup Assistant (at the mini, ~15 min)

Have ready: HDMI cable + monitor, the Logitech keyboard/mouse **USB dongle**
(a Bluetooth-only keyboard makes this much harder), the WiFi password, and a
password for the account — written down, because there is no "forgot
password" on a machine with no screen.

1. HDMI from the mini to the monitor. **Switch the monitor to that input** —
   a blank screen here is nearly always the wrong input, not a dead Mac.
2. Plug in the USB dongle, then power.
3. Power button is a **small round button on the back left**. Press once.
4. **Language** → English. **Region** → Canada.
5. **Accessibility** → Not Now.
6. **Wi-Fi** → your network + password. **Wait for it to connect.**
7. **Data & Privacy** → Continue.
8. **Migration Assistant** → **Not Now**.
9. **Apple ID** → **Set Up Later** → **Skip**. An Apple ID here can
   reintroduce Activation Lock. The box needs none.
10. **Terms** → Agree.
11. **Create a Computer Account**
    - Full name: `Ryan`
    - **Account name: `ryan`** (lowercase, no spaces) — this is your SSH username
    - Password: the one you wrote down
12. **Location Services** → untick → Continue → confirm.
13. **Time Zone** → Vancouver.
14. **Analytics** → untick all.
15. **Screen Time** → Set Up Later.
16. **Siri** → untick "Enable Ask Siri".
17. **If offered FileVault → DECLINE.** Untick it. See *Why* below.
18. **Appearance** → anything. You land on the desktop.

> **Why decline FileVault.** FileVault and automatic login are mutually
> exclusive, and automatic login is what lets this machine come back by
> itself after a power cut. With FileVault on, a reboot stops at a pre-boot
> unlock screen where macOS is not running — no network, no SSH, no screen
> sharing — so you would carry a monitor to it every time the power blinked.

---

## Part 2 — Three clicks (at the mini, ~1 min)

Open  → **System Preferences** (Monterey's name; not "System Settings").

19. **Sharing** → set **Computer Name** to `mac-mini`, then tick:
    - ☑ **Remote Login** ← this is SSH; everything else depends on it
    - ☑ **Screen Sharing** ← the escape hatch, so a GUI task never needs HDMI again
20. **Users & Groups** → padlock → **Login Options** → **Automatic login: Ryan**

> **Why automatic login.** Scheduled jobs run as LaunchAgents, which only
> exist inside a logged-in session. Without this, a reboot leaves the machine
> at the login window with every job silently stopped — and a stopped job
> looks exactly like a working one, because both are silent.

---

## Part 3 — One command (from the MacBook)

21. Confirm it answers:
    ```bash
    ping -c 3 mac-mini.local
    ```
22. Give the mini its own key, then install it:
    ```bash
    ssh-keygen -t ed25519 -f ~/.ssh/mini-ed25519 -C mac-mini -N ""
    ssh-copy-id -i ~/.ssh/mini-ed25519.pub ryan@mac-mini.local
    ```
    Answer the fingerprint prompt with the full word `yes`. One password prompt
    — the last one you should ever see for SSH.
23. Add the shortcut. **The host pattern must include `mac-mini.local`, not just
    `mini`:** `setup-mini.sh` connects as `ryan@mac-mini.local`, and a block
    matching only `mini` is silently skipped, falling back to your default keys
    and prompting for a password on every one of the script's ~15 SSH calls.
    ```bash
    printf '\nHost mini mac-mini.local mac-mini\n    HostName mac-mini.local\n    User ryan\n    IdentityFile ~/.ssh/mini-ed25519\n    IdentitiesOnly yes\n    ControlMaster auto\n    ControlPath ~/.ssh/cm-%%r@%%h:%%p\n    ControlPersist 10m\n' >> ~/.ssh/config
    ```
    `ControlMaster` reuses one connection for the script's many calls instead of
    re-handshaking each time. Don't use an indented `cat <<'EOF'` heredoc here —
    a pasted indented `EOF` does not terminate it and your shell hangs.
24. Install Command Line Tools, then run the setup:
    ```bash
    ssh mini 'xcode-select --install'   # accept the GUI dialog over screen sharing
    cd ~/Developer/mac-mini-setup
    ./setup-mini.sh ryan@mac-mini.local
    ```
    CLT takes ~1 GB and 10–20 minutes; wait for it to finish, or `uv` and the
    Python install fail in confusing ways. Then the script verifies FileVault is
    off, sets all three hostnames, enables screen sharing, configures power
    behaviour, checks automatic login, installs `uv` plus Python, and creates
    `~/.jobstate`. Expect ~2 `sudo` password prompts.

    > **There is no Homebrew on this machine, and never will be.** Homebrew
    > 7.0.0 (Sept 2026) moved Intel Macs to Tier 3, retired its Intel build
    > machines, and its installer now refuses x86_64 outright with no override —
    > it drops Intel entirely in or after Sept 2027. This Mac is Intel forever.
    > So `git` comes from Command Line Tools and Python comes from `uv`. If
    > something later needs a native non-Python tool, add MacPorts *then*.

---

## Part 4 — Prove it, then unplug

**Do this while the monitor is still attached.** If something is wrong, you
want to find out now.

25. SSH with no password prompt:
    ```bash
    ssh mini "hostname; sw_vers -productVersion; uptime"
    ```
26. Screen sharing: Finder → **⌘K** → `vnc://mac-mini.local` → log in → you
    should see the desktop. Close it.
27. **The real test — reboot and confirm it returns on its own.** This is
    the only thing that actually proves automatic login and the power
    settings, and it is better to learn it now than during a power cut:
    ```bash
    ssh -t mini "sudo shutdown -r now"
    rm -f ~/.ssh/cm-*                    # drop the stale multiplexed socket
    sleep 45
    until ssh -o ConnectTimeout=5 mini "uptime"; do sleep 10; done
    ssh mini 'stat -f "console owner: %Su" /dev/console'
    ```
    **The last line is the one that matters.** `console owner: ryan` on a
    freshly booted machine proves it reached a *logged-in session*, not just the
    network — and a logged-in session is what LaunchAgents and browser
    automation actually need. `uptime` answering only proves sshd came up, which
    is equally true of a machine parked at the login window with every scheduled
    job silently stopped.
28. **Unplug the HDMI cable and the USB dongle.** Leave power connected.

---

## Part 5 — The watchdog (do this *before* scheduling anything)

Not optional, and not any project's job. One watchdog covers every scheduled
job on the box, and it has to exist before the first job is installed —
otherwise a job that dies looks exactly like a job that ran and found nothing.

```bash
./install-watchdog.sh ryan@mac-mini.local
```

Installs `~/bin/watchdog.py` and `~/bin/jobstate.py`, plus an hourly
LaunchAgent (`com.ryanxu.watchdog`). Then, once:

29. Create a Google app password at <https://myaccount.google.com/apppasswords>
    for whichever Gmail account you want the mini to mail from — 2-Step
    Verification must be on for *that* account — then write it to the mini.
    The prompt does not echo, and the password never enters your shell history
    or a process argument list:
    ```sh
    printf 'app password: '; stty -echo; read -r PW; stty echo; printf '\n'
    ssh mini "umask 077; mkdir -p ~/.config/mac-mini-watchdog; \
        cat > ~/.config/mac-mini-watchdog/credentials.json" <<JSON
    {"address": "you@gmail.com", "password": "$PW"}
    JSON
    unset PW

    ssh mini '/usr/bin/python3 ~/bin/watchdog.py --test-email'
    ```
    The `stty -echo` form works in both zsh and bash. Do **not** use
    `read -rs -p` — macOS defaults to zsh, where `-p` means coprocess and it
    fails with `read: -p: no coprocess`.
    That file holds the **address as well as** the password, so it is both
    sender and recipient and no email address lives in this repo. Changing
    mailbox means rewriting one file — no code change, no redeploy. The
    watchdog refuses to use it if its mode is readable by anyone else.

    **Not the Keychain**, deliberately: the login Keychain is locked for SSH
    sessions (`User interaction is not allowed`), so the credential could only
    ever be set or tested from the GUI session — on a machine whose whole
    operating model is per-command SSH. It also protects less than it appears
    to here: automatic login keeps a reversible copy of the account password in
    `/etc/kcpassword`, and that password is what encrypts the login Keychain,
    so with FileVault off anyone holding this disk gets both.

    **Until this is done the watchdog is installed but mute**, which is the
    worst of the three states — it looks like coverage and provides none.

### The contract every job must honour

Jobs record outcomes through the shared helper, never by hand-rolling the JSON:

```bash
/usr/bin/python3 ~/bin/jobstate.py success <name> --max-age 7200 --note "..."
/usr/bin/python3 ~/bin/jobstate.py failure <name> --max-age 7200 --note "..."
```

`--max-age` is the job's real cadence plus a grace period. **Set it.** It is the
only thing that lets one generic watchdog distinguish a healthy hourly job from
a daily job that died at lunch, and the 26-hour default hides exactly that.

Two things to know when writing a plist:

- **launchd reads no shell profile**, so `~/.zshenv` does not apply. Use
  absolute paths (`/Users/ryan/.local/bin/uv`) or wrap in `zsh -lc`. A plist
  that merely says `uv` fails with "no such file or directory" — silently.
- The watchdog deliberately runs under `/usr/bin/python3` with stdlib only. The
  thing that reports breakage must not share the failure modes of the things it
  reports on, so it does not depend on `uv`, a managed Python, or any venv.

### What it does

| State | Behaviour |
|---|---|
| Ran, found nothing | one log line, no mail |
| Ran, failed once or twice | counted, no mail |
| Ran, failed ≥3 times consecutively | email, then at most one repeat per 12h |
| **Did not run at all** | **email — stale heartbeat, the state nothing else catches** |
| State file unparseable | email. "Could not look" must never read as "all clear" |
| **LaunchAgent installed but not loaded in launchctl** | **email — catches a job that never got the chance to write a state file at all** |
| Problem resolved | email, so a vanishing alert is never ambiguous |
| Nothing wrong | weekly digest ~09:00 Monday |

That digest is the watchdog watching itself. It cannot alert on its own death,
so the digest's **absence** is the signal: if it stops arriving, assume nothing
is being checked.

```bash
ssh mini '/usr/bin/python3 ~/bin/jobstate.py show'          # every job's state
ssh mini '/usr/bin/python3 ~/bin/watchdog.py --dry-run'     # what it would send
ssh mini 'tail -20 ~/Library/Logs/mac-mini-watchdog.log'
```

### The one failure this watchdog can't see on its own: dying with the box

Everything above runs ON the mini. A power cut, a dead NIC, or a full boot
disk kills the watchdog and whatever alert it would have sent, together —
nothing on this machine can report "this machine is down," because the thing
that would report it is exactly what's down.

That is closed from outside by **healthchecks.io** — a dead-man's switch in a
different failure domain. Each job pings it, and *it*, not the mini, decides
that a ping is late and emails. Deciding here would be useless, since "here"
is exactly what might be dead.

```bash
ssh mini 'cat ~/bin/hc-ping.sh'          # the shared helper: bash + curl, nothing else
ssh mini 'cat ~/.config/healthchecks/ping-key'
```

Every scheduled job wraps its real work in two pings:

```bash
hc-ping.sh <slug> start                  # before the run
hc-ping.sh <slug> "$rc" "$output_file"   # after it, with the exit code and the tail
```

`start` matters more than it looks: it is the only thing that separates a run
that **hung** from one that **never began**. `~/.jobstate/` cannot express
that difference — a hung job writes neither success nor failure, it just ages.
The helper never fails the caller: a monitoring outage must not take the job
with it.

The watchdog pings the `watchdog` check hourly. Note it pings `0` even when it
exits `1` — exit 1 means problems were *found*, which is the watchdog working
correctly, not the watchdog being broken.

Ten checks on the free tier (limit 20). Five report from this box
(`watchdog`, `hktd-check`, `hktd-watcher`, `domainwatch`, plus the HK-TD
report/digest pair); the rest report from elsewhere — including
`cheap-flights-tracker`, a Cloudflare Worker that the mini's watchdog
structurally *cannot* see, because `~/.jobstate/` only exists here.

**Retired 2026-12-01:** `oracle-heartbeat.sh`, `install-oracle-heartbeat.sh`
and the `com.ryanxu.oracle-heartbeat` LaunchAgent, which pinged
`personal-vpn`'s Toronto Oracle box every 5 minutes and alerted via
<https://ntfy.sh/mini-hb-2f2b1a626d714e07b03046c746ead68d>. healthchecks.io
does the same job without a second box to keep alive, and without the coupling
that made the old path fragile: the Oracle IP is ephemeral, so every
`terraform apply -replace` left the heartbeat pointed at a dead host until the
installer was re-run by hand. The ntfy topic will simply go quiet; the receiver
still exists unused in `personal-vpn` (`ansible/heartbeat-receiver.yml`,
`ansible/roles/heartbeat_receiver/`) and removing it is a decision for that
repo.


---

## Part 6 — Afterwards (optional, any time)

- **Tailscale** — reach it from anywhere, and get a residential Canadian IP
  on demand. **Not yet done, and the obvious command does not work:**
  `brew install --cask tailscale` is impossible here (no Homebrew on Intel), so
  it needs the standalone pkg, and Monterey support has to be verified first.
  Design notes, including how this is reached from mainland China, are in
  `~/Developer/personal-vpn/docs/home-network-access.md`.
- **File sharing / Time Machine** — System Preferences → Sharing → File
  Sharing (over the LAN or Tailscale only; never port-forward SMB). One disk
  with no redundancy, so it is **not** a backup: never the only copy of
  anything.
- **Per-project provisioning** — each project brings its own, e.g.
  `hk-td-queue-watcher/provision-mini.sh`.

See `CLAUDE.md` here, and `MAC-MINI-HOME-SERVER.md` here for the
longer reference.

## Part 7 — The dashboard (mini.admin)

`https://mini.ryanxu.dev`: every job's status, on/off, Run now and logs, behind
one password, with no VPN.

    browser -> Worker (web/) -> Cloudflare Access -> tunnel -> control_api.py on the mini

The mini accepts no inbound connection. `control_api.py` listens only on
127.0.0.1 and has no login of its own, so the Access application on
`mini-api.ryanxu.dev` is its only gate. Never point anything at that hostname
without it.

### Run it locally

    cd web && cp .dev.vars.example .dev.vars    # fill in test values
    env -u CLOUDFLARE_API_TOKEN wrangler dev --local-upstream localhost:8787 \
        --var MINI_API_ORIGIN:http://127.0.0.1:8765

Tests: `python3 -m pytest -q` and `node --test web/test/*.test.mjs`.

### Deploy

A merge that touches `web/` deploys through GitHub Actions, using the repository
secret `CLOUDFLARE_DEPLOY_TOKEN` (the "Edit Cloudflare Workers" token template,
limited to this account and `ryanxu.dev`).

The first deploy, or a password change: `bash web/go-live.sh`.

By hand, from `web/`, with `CLOUDFLARE_API_TOKEN` set to that deploy token and
**never** the broad token that may already be in your shell.

The API on the mini is separate. The installer only copies files, and an agent
that is already loaded keeps running the old code until you restart it:

    ./install-mini-admin.sh mini
    ssh mini 'launchctl kickstart -k gui/$(id -u)/com.ryanxu.mini-admin-api'

Do this before deploying a page that needs new API fields.

### Secrets (`wrangler secret put <NAME>`, from `web/`)

| Name | What it is |
|---|---|
| `DASHBOARD_PASSWORD` | the password you type. **Long and random** (a password manager's): there is no second factor, and the throttle only slows guessing |
| `SESSION_SECRET` | random; signs the 30-day session (`openssl rand -hex 32`) |
| `ACCESS_CLIENT_ID`, `ACCESS_CLIENT_SECRET` | Access service token `mini-admin-worker`, **expires 2027-12-28** |
| `CF_ANALYTICS_TOKEN` | a token with only Account → Account Analytics → Read, for the usage panel |

To change the password, put a new `DASHBOARD_PASSWORD`. Existing sessions stay
signed in until you also put a new `SESSION_SECRET`.

### CI watch

`ci_watch.py` runs on the mini every 10 minutes and reads every repo's default
branch. It mails when a workflow turns red or recovers, never per run, and the
dashboard's "CI · waiting on you" panel is the list of what is still red.

It needs `~/.config/ci-watch/token` (mode 600): a fine-grained GitHub token,
all repositories, Actions read-only. When the token expires the job fails and
the watchdog says so. `ci_watch.py --dry-run` prints the mail without sending.

### What it does not show

Run time and memory are blank for scheduled jobs: nothing wraps them in
`cost_wrap.py` yet.

The usage panel shows `bubble-waffle-ordering`: requests, errors and CPU over 24
hours, and its KV writes since 00:00 UTC. The 1,000-a-day allowance is shared by
the whole account, so other Workers' writes are not in that figure. "—" means the
figures could not be read, never zero.
