#!/bin/bash
# Report a job's outcome to healthchecks.io. The companion to jobstate.py.
#
#   hc-ping.sh <slug> start
#   hc-ping.sh <slug> <exit-code> [body-file]
#
# Why both this and jobstate.py: jobstate.py is read by watchdog.py, which runs
# ON this machine and therefore shares its fate. It cannot report that the box
# is off, asleep, or has lost its NIC -- and from anything running here, "the
# mini is off" and "nothing to report" are the same silence. This ping lands in
# a different failure domain, so absence is detectable from outside.
#
# `start` before the run and the exit code after it. That pair distinguishes a
# run that hung (started, never finished) from one that never began -- a
# difference jobstate.py cannot express, because a hung job writes neither a
# success nor a failure and simply ages.
#
# NEVER FATAL. Every path returns 0: a missing key, no network, DNS failure or
# a healthchecks.io outage must not take down the job being monitored. The
# thing that reports breakage must not become a way for the job to break.
#
# Stdlib/curl only, under /bin/bash, for the same reason jobstate.py pins
# /usr/bin/python3: the reporting path must not depend on a project venv.

KEY_FILE="${HC_PING_KEY_FILE:-$HOME/.config/healthchecks/ping-key}"
BASE="${HC_PING_BASE:-https://hc-ping.com}"

slug="${1:-}"
event="${2:-}"
body="${3:-}"

[ -n "$slug" ] && [ -n "$event" ] || exit 0
[ -f "$KEY_FILE" ] || exit 0

key="$(cat "$KEY_FILE" 2>/dev/null)" || exit 0
[ -n "$key" ] || exit 0

url="$BASE/$key/$slug/$event"

if [ -n "$body" ] && [ -f "$body" ]; then
    # Stored by healthchecks.io and shown as "Last Ping Body" in the alert
    # email, so a failure arrives with its reason attached. Capped far below
    # the 100 kB the API accepts, and tail'd so a long log sends its END --
    # which is where the error is.
    tail -c 10000 "$body" | curl -fsS -m 10 --retry 3 -o /dev/null \
        --data-binary @- "$url" >/dev/null 2>&1
else
    curl -fsS -m 10 --retry 3 -o /dev/null "$url" >/dev/null 2>&1
fi

exit 0
