#!/bin/sh
# Push an external "I'm alive" heartbeat to the Oracle Toronto box.
#
# WHY THIS EXISTS. watchdog.py and everything it watches runs ON this
# machine, so a power cut, dead NIC, or full disk kills the watchdog and the
# alert it would have sent, together. Nothing running on the mini can report
# "the mini is down" -- only something that is NOT the mini can. This script
# is the mini's half of that: it pings an independent box (personal-vpn's
# Toronto Oracle instance) every few minutes. That box's own
# heartbeat-check.sh cron (ansible/roles/heartbeat_receiver in the
# personal-vpn repo) decides whether the ping is late and alerts if so --
# deciding here would be useless, since "here" is exactly what might be down.
#
# The SSH key used (~/.ssh/oracle_heartbeat_ed25519) is restricted server-side
# to running exactly one command (see personal-vpn's authorized_keys entry);
# it cannot get a shell even if it leaked.
#
# Also records success/failure locally via jobstate.py, so a push that is
# failing for a mini-side reason (bad key, DNS, local network blip) shows up
# in the normal hourly digest too -- that is a different, useful signal from
# Oracle's "total silence" alert, and costs nothing extra to report.
set -eu

ORACLE_HOST="${ORACLE_HEARTBEAT_HOST:-155.248.219.144}"
ORACLE_USER="${ORACLE_HEARTBEAT_USER:-heartbeat}"
KEY="${ORACLE_HEARTBEAT_KEY:-$HOME/.ssh/oracle_heartbeat_ed25519}"
JOBSTATE="$(dirname "$0")/jobstate.py"
# Pushed every 5 minutes (see com.ryanxu.oracle-heartbeat.plist); max-age
# gives room for a couple of missed/slow pushes before the LOCAL digest
# calls it failing. Oracle's own stale threshold is separate and longer.
MAX_AGE=1800

if ssh -i "$KEY" -o IdentitiesOnly=yes -o ConnectTimeout=10 \
       -o StrictHostKeyChecking=accept-new -o BatchMode=yes \
       "$ORACLE_USER@$ORACLE_HOST" true 2>/tmp/oracle-heartbeat.err; then
    /usr/bin/python3 "$JOBSTATE" success oracle-heartbeat --max-age "$MAX_AGE" >/dev/null
else
    reason="$(tail -c 500 /tmp/oracle-heartbeat.err 2>/dev/null)"
    /usr/bin/python3 "$JOBSTATE" failure oracle-heartbeat --max-age "$MAX_AGE" \
        --note "ssh to $ORACLE_HOST failed: $reason" >/dev/null
    exit 1
fi
