#!/bin/bash
# Install the mini-admin control API + its heartbeat on the mini.
# RUN THIS ON YOUR MACBOOK.
#
#   ./install-mini-admin.sh ryan@mac-mini.local
#
# Two LaunchAgents: com.ryanxu.mini-admin-api (the long-running HTTP server,
# control_api.py) and com.ryanxu.mini-admin-heartbeat (the scheduled job
# that proves the server is actually answering -- a long-running server
# can't ping jobstate.py/hc-ping.sh about itself the way a one-shot job
# does on exit).
#
# Requires install-watchdog.sh to have been run first (needs ~/bin/jobstate.py
# and ~/bin/hc-ping.sh already in place -- control_api.py and
# mini_admin_heartbeat.py both call them).
#
# Idempotent: safe to re-run after editing control_api.py or either plist.
#
# Deliberately does NOT launchctl bootstrap anything. Installing a
# LaunchAgent and starting it are separate decisions on this machine --
# "nothing starts itself" -- and a network-listening server is exactly the
# kind of thing that should not silently come alive mid-install. The
# commands to start it are printed at the end; run them by hand.
set -euo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 user@host   e.g. $0 ryan@mac-mini.local"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
API_LABEL="com.ryanxu.mini-admin-api"
HEARTBEAT_LABEL="com.ryanxu.mini-admin-heartbeat"
CI_LABEL="com.ryanxu.ci-watch"

say() { printf "\n\033[1m== %s\033[0m\n" "$1"; }
ok()  { printf "   \xe2\x9c\x93 %s\n" "$1"; }
bad() { printf "   \xe2\x9c\x97 %s\n" "$1"; }

say "0. Reachable?"
ssh "$TARGET" true 2>/dev/null || { bad "cannot ssh to $TARGET"; exit 1; }
REMOTE_HOME="$(ssh "$TARGET" 'echo $HOME')"
ok "$TARGET  (home: $REMOTE_HOME)"

say "1. jobstate.py / hc-ping.sh already installed?"
ssh "$TARGET" "test -x ~/bin/jobstate.py && test -x ~/bin/hc-ping.sh" \
  || { bad "~/bin/jobstate.py or ~/bin/hc-ping.sh missing -- run ./install-watchdog.sh $TARGET first"; exit 1; }
ok "~/bin/jobstate.py and ~/bin/hc-ping.sh present"

say "2. Install the scripts"
ssh "$TARGET" "mkdir -p ~/bin ~/Library/Logs ~/Library/LaunchAgents"
# cost_wrap.py and watchdog.py are both hard dependencies of control_api.py
# (classify_job(), disabled_labels()) even though neither has its own plist
# here -- install-watchdog.sh deploys watchdog.py too, but this script must
# not assume it was re-run after watchdog.py last changed, and cost_wrap.py
# is the sole writer of ~/.jobcost (no other installer deploys it at all).
# status_email.py and monitor_email.py are watchdog.py's own module-level
# imports -- deploying watchdog.py without them leaves `import watchdog`
# failing on the target, which the verification step below would otherwise
# blame on control_api.py. install-watchdog.sh deploys monitor_email.py but
# not status_email.py; don't assume either was deployed by it.
scp -q "$HERE/control_api.py" "$HERE/jobs_registry.py" "$HERE/mini_admin_heartbeat.py" "$HERE/ci_watch.py" \
    "$HERE/cost_wrap.py" "$HERE/watchdog.py" "$HERE/status_email.py" "$HERE/monitor_email.py" \
    "$TARGET:bin/"
ssh "$TARGET" "chmod +x ~/bin/control_api.py ~/bin/mini_admin_heartbeat.py ~/bin/ci_watch.py ~/bin/cost_wrap.py ~/bin/watchdog.py"
ok "~/bin/control_api.py, ~/bin/jobs_registry.py, ~/bin/mini_admin_heartbeat.py, ~/bin/cost_wrap.py, ~/bin/watchdog.py, ~/bin/status_email.py, ~/bin/monitor_email.py"

say "3. Install the LaunchAgent plists"
for LABEL in "$API_LABEL" "$HEARTBEAT_LABEL" "$CI_LABEL"; do
    sed "s#__HOME__#$REMOTE_HOME#g" "$HERE/launchd/$LABEL.plist" > "/tmp/$LABEL.plist"
    scp -q "/tmp/$LABEL.plist" "$TARGET:Library/LaunchAgents/$LABEL.plist"
    rm -f "/tmp/$LABEL.plist"
    ssh "$TARGET" "plutil -lint ~/Library/LaunchAgents/$LABEL.plist" >/dev/null
    ok "$LABEL.plist written and valid"
done

say "4. Does control_api.py actually import under the real interpreter?"
# The whole point of this check: pytest on the MacBook runs under a newer
# Python than the mini's /usr/bin/python3 (3.9.6 as of writing). A module
# using 3.10+-only syntax (PEP 604 `X | Y` annotations, match/case, ...)
# imports fine under pytest and then crash-loops the instant launchd starts
# it for real -- this is exactly what happened with jobs_registry.py's
# `dict | None` before it was fixed. Catches that class of bug before
# anything is ever bootstrapped, not after.
if ssh "$TARGET" "/usr/bin/python3 -c 'import sys; sys.path.insert(0, \"$REMOTE_HOME/bin\"); import control_api'"; then
    ok "control_api.py imports cleanly under /usr/bin/python3"
else
    bad "control_api.py FAILED TO IMPORT under /usr/bin/python3 -- the API will crash-loop if bootstrapped. Do not start it until this is fixed."
    exit 1
fi

say "Done -- nothing started"
cat <<EOF
   Installed, not loaded. launchctl bootstrap each one by hand when you're
   ready to actually open the port and start polling it:

     ssh $TARGET "launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$API_LABEL.plist"
     ssh $TARGET "launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$HEARTBEAT_LABEL.plist"
     ssh $TARGET "launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$CI_LABEL.plist"

   $CI_LABEL also needs ~/.config/ci-watch/token on the mini (mode 600).

   Then check both actually loaded:

     ssh $TARGET "launchctl print gui/\$(id -u)/$API_LABEL | head -5"
     ssh $TARGET "launchctl print gui/\$(id -u)/$HEARTBEAT_LABEL | head -5"

   And add mini-admin-api to healthchecks.io's Tier 1 list (same place the
   other Tier 1 checks live -- see MAC-MINI-SETUP-STATUS.md) so the mini
   going dark reads as a problem from outside the box too, not just from
   mini_admin_heartbeat.py's own jobstate.py write.
EOF
echo
