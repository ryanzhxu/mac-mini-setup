#!/usr/bin/env python3
"""Heartbeat for mini-admin-api -- the thing that notices if the control
API silently stops answering.

control_api.py runs as a long-lived LaunchAgent (RunAtLoad + KeepAlive), not
a scheduled job, so it cannot report its own health the way every other job
on this box does by calling jobstate.py/hc-ping.sh when it exits. This
script is the scheduled job instead: every 5 minutes it polls the API's own
GET /jobs route as a liveness probe -- any 200 response means "alive", no
job-level detail needed -- and reports the result through the same shared
conventions as everything else here (CLAUDE.md's "a job that cannot tell
you it is broken does not get scheduled" rule).

Stdlib-only, under /usr/bin/python3, for the same reason as jobstate.py and
hc-ping.sh: the reporting path must not depend on uv, a managed Python, or
any project's venv.
"""

import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8765/jobs"
TIMEOUT_SECONDS = 5
MAX_AGE_SECONDS = 900  # 5-minute cadence plus grace
# Both jobs start together at login, so the first probe can beat the service:
# after a boot the tunnel needed over a minute. Keep trying for 3 minutes before
# calling it a failure, still inside the 5-minute cadence.
ATTEMPTS = 19
RETRY_SECONDS = 10

JOBSTATE = Path.home() / "bin" / "jobstate.py"
HC_PING = Path.home() / "bin" / "hc-ping.sh"


def api_is_alive():
    try:
        with urllib.request.urlopen(URL, timeout=TIMEOUT_SECONDS) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def api_comes_alive():
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(RETRY_SECONDS)
        if api_is_alive():
            return True
    return False


def main():
    if api_comes_alive():
        subprocess.run(
            ["/usr/bin/python3", str(JOBSTATE), "success", "mini-admin-api",
             "--max-age", str(MAX_AGE_SECONDS)],
            check=False,
        )
        subprocess.run([str(HC_PING), "mini-admin-api", "0"], check=False)
        return 0

    subprocess.run(
        ["/usr/bin/python3", str(JOBSTATE), "failure", "mini-admin-api"],
        check=False,
    )
    subprocess.run([str(HC_PING), "mini-admin-api", "1"], check=False)
    return 1


if __name__ == "__main__":
    sys.exit(main())
