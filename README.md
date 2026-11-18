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
22. Install your key so you are not typing passwords:
    ```bash
    ssh-copy-id ryan@mac-mini.local
    ```
23. Add a shortcut:
    ```bash
    cat >> ~/.ssh/config <<'EOF'

    Host mini
        HostName mac-mini.local
        User ryan
    EOF
    ```
24. Run the setup:
    ```bash
    cd ~/Developer/mac-mini-setup
    ./setup-mini.sh ryan@mac-mini.local
    ```
    It verifies FileVault is off, sets the hostname, enables screen sharing,
    configures power behaviour, checks automatic login, and installs the
    developer baseline (command line tools, Homebrew, git, Python).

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
    ssh mini "sudo shutdown -r now"
    sleep 90
    ssh mini "uptime"
    ```
    If that last command answers, the machine is genuinely headless-ready.
28. **Unplug the HDMI cable and the USB dongle.** Leave power connected.

---

## Part 5 — Afterwards (optional, any time)

- **Tailscale** — reach it from anywhere, and get a residential Canadian IP
  on demand:
  ```bash
  ssh mini 'brew install --cask tailscale'
  ssh -t mini 'sudo tailscale up --advertise-exit-node --ssh'
  ```
- **File sharing / Time Machine** — System Preferences → Sharing → File
  Sharing (over the LAN or Tailscale only; never port-forward SMB). One disk
  with no redundancy, so it is **not** a backup: never the only copy of
  anything.
- **Per-project provisioning** — each project brings its own, e.g.
  `hk-td-queue-watcher/provision-mini.sh`.

See `CLAUDE.md` here, and `~/Developer/MAC-MINI-HOME-SERVER.md` for the
longer reference.
