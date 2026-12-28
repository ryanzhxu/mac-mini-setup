#!/bin/bash
# Install the job that keeps Tailscale connected on the mini.
# RUN THIS ON YOUR MACBOOK.
#
#   ./install-tailscale-keepup.sh mini
#
# Expects, already on the mini: Tailscale.app, signed in, plus jobstate.py and
# hc-ping.sh from install-watchdog.sh.
#
# Installs and verifies only. Nothing starts itself: the start command is
# printed at the end.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 host   e.g. $0 mini"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.ryanxu.tailscale-keepup"

ssh "$TARGET" 'test -x /Applications/Tailscale.app/Contents/MacOS/Tailscale && test -x ~/bin/jobstate.py && test -x ~/bin/hc-ping.sh' \
  || { echo "cannot reach $TARGET, or a prerequisite above is missing"; exit 1; }
REMOTE_HOME="$(ssh "$TARGET" 'echo $HOME')"

scp -q "$HERE/tailscale_keepup.py" "$TARGET:bin/"
sed "s#__HOME__#$REMOTE_HOME#g" "$HERE/launchd/$LABEL.plist" \
  | ssh "$TARGET" "cat > ~/Library/LaunchAgents/$LABEL.plist"
# plistlib, not plutil: it is what watchdog.py reads these with.
ssh "$TARGET" "/usr/bin/python3 -c 'import plistlib,sys; plistlib.load(open(sys.argv[1],\"rb\"))' ~/Library/LaunchAgents/$LABEL.plist"
echo "installed $LABEL"

echo
echo "Installed, not loaded. To start:"
echo "  ssh $TARGET 'launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$LABEL.plist'"
