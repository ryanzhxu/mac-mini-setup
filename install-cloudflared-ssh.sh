#!/bin/bash
# Install the SSH tunnel LaunchAgent + its heartbeat on the mini.
# RUN THIS ON YOUR MACBOOK.
#
#   ./install-cloudflared-ssh.sh mini
#
# Expects, already on the mini: ~/bin/cloudflared, ~/.cloudflared/config.yml
# and its credentials file (the tunnel, DNS record and Access app are created
# in Cloudflare, not here), plus jobstate.py and hc-ping.sh from
# install-watchdog.sh.
#
# Installs and verifies only. Nothing starts itself: the start commands are
# printed at the end.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 host   e.g. $0 mini"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
LABELS="com.ryanxu.cloudflared-ssh com.ryanxu.cloudflared-ssh-heartbeat"

ssh "$TARGET" 'test -x ~/bin/cloudflared && test -f ~/.cloudflared/config.yml && test -x ~/bin/jobstate.py && test -x ~/bin/hc-ping.sh' \
  || { echo "cannot reach $TARGET, or a prerequisite above is missing"; exit 1; }
REMOTE_HOME="$(ssh "$TARGET" 'echo $HOME')"

scp -q "$HERE/cloudflared_heartbeat.py" "$TARGET:bin/"

for LABEL in $LABELS; do
    sed "s#__HOME__#$REMOTE_HOME#g" "$HERE/launchd/$LABEL.plist" \
      | ssh "$TARGET" "cat > ~/Library/LaunchAgents/$LABEL.plist"
    # plistlib, not plutil: it is what watchdog.py reads these with.
    ssh "$TARGET" "/usr/bin/python3 -c 'import plistlib,sys; plistlib.load(open(sys.argv[1],\"rb\"))' ~/Library/LaunchAgents/$LABEL.plist"
    echo "installed $LABEL"
done

echo
echo "Installed, not loaded. To start:"
for LABEL in $LABELS; do
    echo "  ssh $TARGET 'launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$LABEL.plist'"
done
