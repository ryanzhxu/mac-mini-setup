#!/bin/bash
# Install the heartbeat watchdog and the shared jobstate helper on the mini.
# RUN THIS ON YOUR MACBOOK.
#
#   ./install-watchdog.sh ryan@mac-mini.local
#
# This is machine-level infrastructure, not any project's: one watchdog covers
# every scheduled job on the box. It must exist BEFORE the first project
# schedules anything, because until it does, a job that dies looks exactly like
# a job that ran and found nothing.
#
# Idempotent: safe to re-run after editing watchdog.py or jobstate.py.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 user@host   e.g. $0 ryan@mac-mini.local"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.ryanxu.watchdog"

say() { printf "\n\033[1m== %s\033[0m\n" "$1"; }
ok()  { printf "   ✓ %s\n" "$1"; }
bad() { printf "   ✗ %s\n" "$1"; }

say "0. Reachable?"
ssh "$TARGET" true 2>/dev/null || { bad "cannot ssh to $TARGET"; exit 1; }
REMOTE_HOME="$(ssh "$TARGET" 'echo $HOME')"
ok "$TARGET  (home: $REMOTE_HOME)"

say "1. Install the scripts"
ssh "$TARGET" "mkdir -p ~/bin ~/.jobstate ~/Library/Logs ~/Library/LaunchAgents"
scp -q "$HERE/watchdog.py" "$HERE/jobstate.py" "$HERE/monitor_email.py" "$HERE/hc-ping.sh" "$TARGET:bin/"
ssh "$TARGET" "chmod +x ~/bin/watchdog.py ~/bin/jobstate.py ~/bin/hc-ping.sh"
ok "~/bin/watchdog.py, ~/bin/jobstate.py, ~/bin/monitor_email.py and ~/bin/hc-ping.sh"

say "2. Install the hourly LaunchAgent"
# Absolute paths and /usr/bin/python3 on purpose. launchd reads no shell
# profile, so ~/.zshenv does not apply here, and the watchdog must not depend
# on uv or any project venv -- the thing that reports breakage must not share
# the failure modes of the things it reports on.
PLIST="$(mktemp -t watchdog-plist)"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>              <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>$REMOTE_HOME/bin/watchdog.py</string>
    </array>
    <key>StartInterval</key>      <integer>3600</integer>
    <key>RunAtLoad</key>          <true/>
    <key>StandardOutPath</key>    <string>$REMOTE_HOME/Library/Logs/$LABEL.out.log</string>
    <key>StandardErrorPath</key>  <string>$REMOTE_HOME/Library/Logs/$LABEL.err.log</string>
</dict>
</plist>
PLISTEOF
scp -q "$PLIST" "$TARGET:Library/LaunchAgents/$LABEL.plist"
rm -f "$PLIST"
ssh "$TARGET" "plutil -lint ~/Library/LaunchAgents/$LABEL.plist" >/dev/null
# bootout before bootstrap so re-running picks up an edited plist.
ssh "$TARGET" "launchctl bootout gui/\$(id -u)/$LABEL 2>/dev/null || true; \
               launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$LABEL.plist"
ssh "$TARGET" "launchctl print gui/\$(id -u)/$LABEL >/dev/null 2>&1" \
    && ok "loaded, runs hourly and at login" \
    || { bad "LaunchAgent did not load"; exit 1; }

say "3. Can it actually reach you?"
CREDS='~/.config/mac-mini-watchdog/credentials.json'
TESTED='~/.config/mac-mini-watchdog/.test-email-sent'
if ssh "$TARGET" "test -f $CREDS"; then
    ok "credentials present"
    if ssh "$TARGET" "test -f $TESTED"; then
        ok "mail path already verified — not re-sending on every redeploy"
        echo "   (to re-check by hand: ssh $TARGET '/usr/bin/python3 ~/bin/watchdog.py --test-email')"
    else
        ssh "$TARGET" "/usr/bin/python3 ~/bin/watchdog.py --test-email" \
            && { ok "test email sent — check your inbox"; ssh "$TARGET" "touch $TESTED"; } \
            || bad "test email FAILED (see above)"
    fi
else
    bad "NO CREDENTIALS YET — the watchdog cannot warn you about anything"
    cat <<EOF
   A watchdog that cannot send mail is worse than none: it looks installed.
   Two steps, once. The file holds the address as well as the password, so no
   mailbox is baked into this repo.

   1. Create a Google app password for whichever Gmail account you want the
      mini to mail from. 2-Step Verification must be on for *that* account:
        https://myaccount.google.com/apppasswords
   2. Write it to the mini. This prompt does not echo, and the password never
      lands in your shell history or in a process argument list. The stty form
      works in both zsh and bash -- "read -rs -p" does NOT, since macOS
      defaults to zsh where -p means coprocess:

        printf 'app password: '; stty -echo; read -r PW; stty echo; printf '\\n'
        ssh $TARGET "umask 077; mkdir -p ~/.config/mac-mini-watchdog; \\
            cat > ~/.config/mac-mini-watchdog/credentials.json" <<JSON
        {"address": "you@gmail.com", "password": "\$PW"}
        JSON
        unset PW

   Then re-run this script, or just:
        ssh $TARGET '/usr/bin/python3 ~/bin/watchdog.py --test-email'

   Not the Keychain: it is locked for SSH sessions, so the credential could
   only be set or tested from the GUI session. With automatic login and no
   FileVault it also protects little -- /etc/kcpassword already holds a
   reversible copy of the password that encrypts it.
EOF
fi

say "4. What it sees right now"
ssh "$TARGET" "/usr/bin/python3 ~/bin/watchdog.py --dry-run" || true

say "Done"
cat <<EOF
   Jobs record themselves with the shared helper -- not hand-rolled JSON:

     /usr/bin/python3 ~/bin/jobstate.py success <name> --max-age 7200 --note "..."
     /usr/bin/python3 ~/bin/jobstate.py failure <name> --max-age 7200 --note "..."

   --max-age is the job's real cadence plus a grace period. Set it. It is the
   only thing that lets one watchdog tell a healthy hourly job from a daily job
   that died at lunch; the 26h default will hide exactly that.

   Inspect:  ssh $TARGET '/usr/bin/python3 ~/bin/jobstate.py show'
   Logs:     ssh $TARGET 'tail -20 ~/Library/Logs/mac-mini-watchdog.log'

   You should receive a weekly digest around ${WATCHDOG_DIGEST_HOUR:-9}:00 on
   Mondays (override the day with WATCHDOG_DIGEST_WEEKDAY, Monday=0). That
   digest is the watchdog watching itself: if it ever stops arriving, assume
   nothing is being checked. Silence has to mean something.
EOF
echo
