#!/bin/bash
# Install the Oracle external heartbeat pusher on the mini.
# RUN THIS ON YOUR MACBOOK, after personal-vpn's heartbeat-receiver.yml has
# been applied to the Toronto box (that is what creates the `heartbeat` user
# and the restricted authorized_keys entry this script's key relies on).
#
#   ./install-oracle-heartbeat.sh ryan@mac-mini.local
#
# WHY THIS EXISTS, separately from install-watchdog.sh: watchdog.py watches
# every job ON this machine, but nothing on this machine can report "this
# machine itself is down." This pusher pings an independent box (Oracle
# Toronto, via personal-vpn's heartbeat_receiver role) every 5 minutes; THAT
# box decides whether the ping is late and alerts, because deciding here
# would be useless if "here" is exactly what died.
#
# Idempotent: safe to re-run after editing oracle-heartbeat.sh.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 user@host   e.g. $0 ryan@mac-mini.local"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.ryanxu.oracle-heartbeat"
KEY_NAME="oracle_heartbeat_ed25519"

say() { printf "\n\033[1m== %s\033[0m\n" "$1"; }
ok()  { printf "   ✓ %s\n" "$1"; }
bad() { printf "   ✗ %s\n" "$1"; }

say "0. Reachable?"
ssh "$TARGET" true 2>/dev/null || { bad "cannot ssh to $TARGET"; exit 1; }
REMOTE_HOME="$(ssh "$TARGET" 'echo $HOME')"
ok "$TARGET  (home: $REMOTE_HOME)"

say "1. Dedicated SSH key (mini -> Oracle only, never the other way)"
if ssh "$TARGET" "test -f ~/.ssh/$KEY_NAME"; then
    ok "~/.ssh/$KEY_NAME already exists"
else
    ssh "$TARGET" "ssh-keygen -t ed25519 -N '' -f ~/.ssh/$KEY_NAME -C oracle-heartbeat@mac-mini -q"
    ok "generated ~/.ssh/$KEY_NAME"
fi
PUBKEY="$(ssh "$TARGET" "cat ~/.ssh/$KEY_NAME.pub")"
ok "public key: $PUBKEY"
echo "   If this does not match heartbeat_public_key in personal-vpn's"
echo "   ansible/roles/heartbeat_receiver/defaults/main.yml, update that file"
echo "   and re-run: ansible-playbook ansible/heartbeat-receiver.yml"

say "2. Install the pusher script"
scp -q "$HERE/oracle-heartbeat.sh" "$TARGET:bin/"
ssh "$TARGET" "chmod +x ~/bin/oracle-heartbeat.sh"
ok "~/bin/oracle-heartbeat.sh"

say "3. Install the 5-minute LaunchAgent"
PLIST="$(mktemp -t oracle-heartbeat-plist)"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>              <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/sh</string>
        <string>$REMOTE_HOME/bin/oracle-heartbeat.sh</string>
    </array>
    <key>StartInterval</key>      <integer>300</integer>
    <key>RunAtLoad</key>          <true/>
    <key>StandardOutPath</key>    <string>$REMOTE_HOME/Library/Logs/$LABEL.out.log</string>
    <key>StandardErrorPath</key>  <string>$REMOTE_HOME/Library/Logs/$LABEL.err.log</string>
</dict>
</plist>
PLISTEOF
scp -q "$PLIST" "$TARGET:Library/LaunchAgents/$LABEL.plist"
rm -f "$PLIST"
ssh "$TARGET" "plutil -lint ~/Library/LaunchAgents/$LABEL.plist" >/dev/null
ssh "$TARGET" "launchctl bootout gui/\$(id -u)/$LABEL 2>/dev/null || true; \
               launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$LABEL.plist"
ssh "$TARGET" "launchctl print gui/\$(id -u)/$LABEL >/dev/null 2>&1" \
    && ok "loaded, pushes every 5 minutes and at login" \
    || { bad "LaunchAgent did not load"; exit 1; }

say "4. Does it actually reach Oracle?"
if ssh "$TARGET" "~/bin/oracle-heartbeat.sh"; then
    ok "pushed successfully"
else
    bad "push FAILED -- expected until heartbeat-receiver.yml is applied on the Toronto box"
fi

say "Done"
cat <<EOF
   Local visibility: this pusher also registers with jobstate.py, so a
   failing push shows up in the normal hourly digest as job "oracle-heartbeat"
   -- a different, useful signal from Oracle's own "total silence" alert.

     ssh $TARGET '/usr/bin/python3 ~/bin/jobstate.py show oracle-heartbeat'

   The Oracle IP is ephemeral (personal-vpn's burned-IP runbook rotates it).
   If that happens, update ORACLE_HEARTBEAT_HOST in oracle-heartbeat.sh (or
   set it in the LaunchAgent's EnvironmentVariables) and re-run this script.
EOF
echo
