#!/bin/bash
# Configure a Mac mini as an always-on headless home server.
# RUN THIS ON YOUR MACBOOK, not on the mini.
#
#   ./setup-mini.sh ryan@mac-mini.local
#
# Does everything that can be done over SSH. The two things it cannot do are
# the two that physically need a human at the machine:
#   1. macOS Setup Assistant -- no user, no network, no sshd exists yet, so
#      there is nothing to send a script to
#   2. System Preferences -> Sharing -> tick "Remote Login"
#
# Idempotent: safe to re-run. Project-agnostic: sets up the machine, not any
# particular app. Per-project provisioning belongs in that project's repo.
set -euo pipefail

TARGET="${1:-}"
HOSTNAME_WANTED="${2:-mac-mini}"
PYTHON_WANTED="3.12"
[ -n "$TARGET" ] || { echo "usage: $0 user@host [hostname]   e.g. $0 ryan@mac-mini.local"; exit 1; }
REMOTE_USER="${TARGET%%@*}"

say() { printf "\n\033[1m== %s\033[0m\n" "$1"; }
ok()  { printf "   ✓ %s\n" "$1"; }
bad() { printf "   ✗ %s\n" "$1"; }
sshq() { ssh "$TARGET" "$@"; }
ssht() { ssh -t "$TARGET" "$@"; }   # -t so sudo can prompt

say "0. Reachable?"
if ! sshq "true" 2>/dev/null; then
    bad "cannot ssh to $TARGET"
    echo "   On the mini: System Preferences -> Sharing -> tick 'Remote Login'"
    echo "   Then from here:  ssh-copy-id $TARGET"
    exit 1
fi
ok "$(sshq hostname): macOS $(sshq 'sw_vers -productVersion') on $(sshq 'uname -m')"

say "1. FileVault must be OFF"
# FileVault and automatic login are mutually exclusive, and automatic login
# is what lets a headless box come back by itself after a power cut. With
# FileVault on, a reboot halts at a pre-boot unlock screen where macOS is not
# running at all -- no network, no SSH, no screen sharing. A machine in a
# cupboard must never need a monitor carried to it because the power blinked.
if sshq 'fdesetup status' | grep -qi "FileVault is Off"; then
    ok "off"
else
    bad "FileVault is ON — $(sshq 'fdesetup status')"
    echo "   On the mini: System Preferences -> Security & Privacy -> FileVault"
    echo "   -> Turn Off. Wait for decryption to finish, then re-run this."
    exit 1
fi

say "2. Hostname"
# Check all three names, not just ComputerName. Setting the Computer Name in the
# Sharing pane sets ComputerName and LocalHostName but leaves HostName alone, so
# testing one value reports success for a state the machine has not reached.
NAMES_OK=1
for key in ComputerName LocalHostName HostName; do
    sshq "scutil --get $key" 2>/dev/null | grep -qx "$HOSTNAME_WANTED" || NAMES_OK=0
done
if [ "$NAMES_OK" = 1 ]; then
    ok "already $HOSTNAME_WANTED (ComputerName, LocalHostName, HostName)"
else
    ssht "sudo scutil --set ComputerName $HOSTNAME_WANTED && \
          sudo scutil --set LocalHostName $HOSTNAME_WANTED && \
          sudo scutil --set HostName $HOSTNAME_WANTED"
    ok "set to $HOSTNAME_WANTED (reachable as $HOSTNAME_WANTED.local)"
fi

say "3. Screen sharing"
# The escape hatch: lets a GUI-only task be done without ever reconnecting
# a monitor. Worth having before you need it.
if sshq "launchctl list 2>/dev/null | grep -q com.apple.screensharing"; then
    ok "already on"
else
    ssht "sudo launchctl enable system/com.apple.screensharing 2>/dev/null || true; \
          sudo launchctl load -w /System/Library/LaunchDaemons/com.apple.screensharing.plist 2>/dev/null || true"
    ok "enabled — Finder ⌘K -> vnc://$HOSTNAME_WANTED.local"
fi

say "4. Power behaviour"
ssht "sudo pmset -a sleep 0 disksleep 0 womp 1 autorestart 1 displaysleep 10"
sshq "pmset -g custom | grep -E '^ (sleep|disksleep|womp|autorestart)' | sed 's/^/  /'" || true
ok "never sleeps; wakes for network; restarts itself after a power cut"

say "5. Automatic login"
# LaunchAgents only run inside a logged-in user session. Without automatic
# login, any reboot leaves the machine at the login window with every
# scheduled job silently stopped -- and silence is exactly what a scheduled
# job looks like when it is working.
CURRENT="$(sshq "defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser 2>/dev/null" || true)"
if [ "$CURRENT" = "$REMOTE_USER" ]; then
    ok "set to $REMOTE_USER"
else
    bad "NOT SET — scheduled jobs will not survive a reboot"
    echo "   Scripting it means writing an obfuscated password into"
    echo "   /etc/kcpassword, which is weak by design. The GUI click is safer:"
    echo "     System Preferences -> Users & Groups -> unlock ->"
    echo "     Login Options -> Automatic login: $REMOTE_USER"
    echo "   (Do it over screen sharing; no monitor needed.)"
fi

say "6. Developer baseline"
if sshq "xcode-select -p >/dev/null 2>&1"; then
    ok "command line tools"
else
    bad "command line tools missing"
    echo "   ssh $TARGET 'xcode-select --install'  then accept the GUI prompt"
    echo "   over screen sharing, and re-run this."
    exit 1
fi
ok "$(sshq 'git --version')"   # Command Line Tools already ship git; nothing to install
# Deliberately no Homebrew. Homebrew 7.0.0 (2026-09-13) moved Intel Macs to
# Tier 3, retired its Intel build machines, and its installer now refuses
# x86_64 outright with no override flag -- it will drop Intel entirely in or
# after 2027-09. This machine is Intel and will never be anything else. uv is a
# single static binary that manages Python versions on its own, which is all a
# box that only runs Python jobs actually needs. If something later needs a
# native non-Python tool, add MacPorts then -- not speculatively now.
UVENV='export PATH="$HOME/.local/bin:$PATH"'
if sshq "$UVENV; command -v uv >/dev/null 2>&1"; then
    ok "$(sshq "$UVENV; uv --version")"
else
    sshq "curl -fsSL https://astral.sh/uv/install.sh | sh" >/dev/null 2>&1
    sshq "$UVENV; command -v uv >/dev/null 2>&1" || { bad "uv install failed"; exit 1; }
    ok "$(sshq "$UVENV; uv --version") installed"
fi
# Make uv visible to non-interactive SSH and to LaunchAgents, not just to a
# login shell -- a scheduled job that cannot find uv fails silently.
sshq "grep -q .local/bin ~/.zshenv 2>/dev/null || echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshenv"
ok "~/.zshenv exports ~/.local/bin"
# Do not gate this on `uv python list --only-installed` -- that also reports the
# system interpreter CLT ships (3.9.6), so a presence check passes while the
# wanted version is absent. `uv python install` is already idempotent, so just
# run it and then prove the specific version resolves.
sshq "$UVENV; uv python install $PYTHON_WANTED" >/dev/null 2>&1 || true
PYPATH="$(sshq "$UVENV; uv python find $PYTHON_WANTED" 2>/dev/null || true)"
if [ -n "$PYPATH" ]; then
    ok "python $PYTHON_WANTED — $PYPATH"
else
    bad "python $PYTHON_WANTED not installed"
    exit 1
fi

say "7. Keep it awake and tidy"
sshq "mkdir -p ~/.jobstate" && ok "~/.jobstate created (shared heartbeat dir — see README)"

say "Done. What is deliberately NOT done"
cat <<EOF
   - No app is installed or scheduled. Per-project provisioning lives in
     each project's own repo, not here.
   - Nothing is started. Turning a scheduled job on is always a decision.

   Verify the machine is genuinely headless-ready:

     ssh $TARGET 'uptime; df -h /; pmset -g | grep -E "sleep|autorestart"'

   Then reboot once and confirm it comes back on its own -- this is the only
   real test of steps 4 and 5, and it is better to find out now than during
   a power cut in February:

     ssh $TARGET 'sudo shutdown -r now'
     sleep 60 && ssh $TARGET 'uptime'
EOF
echo
