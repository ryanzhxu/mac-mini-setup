#!/usr/bin/env python3
"""Heartbeat for the Cloudflare Tunnel that carries SSH into this box.

A loaded LaunchAgent is not a connected tunnel, so this asks cloudflared
itself: /ready answers 200 only while it holds a connection to Cloudflare.
Same jobstate.py + hc-ping.sh convention, and stdlib-only under
/usr/bin/python3, as mini_admin_heartbeat.py.
"""

import subprocess
import sys
import time
import urllib.request
from pathlib import Path

# Pinned by --metrics in com.ryanxu.cloudflared-ssh.plist. Outside cloudflared's
# default 20241-20245 so a hand-started cloudflared can never answer for it.
URL = "http://127.0.0.1:20250/ready"
NAME = "cloudflared-ssh"
TIMEOUT_SECONDS = 5
MAX_AGE_SECONDS = 900  # 5-minute cadence plus grace
# Both jobs start together at login, so the first probe can beat the service:
# after a boot the tunnel needed over a minute. Keep trying for 3 minutes before
# calling it a failure, still inside the 5-minute cadence.
ATTEMPTS = 19
RETRY_SECONDS = 10

JOBSTATE = Path.home() / "bin" / "jobstate.py"
HC_PING = Path.home() / "bin" / "hc-ping.sh"


def tunnel_is_ready():
    try:
        with urllib.request.urlopen(URL, timeout=TIMEOUT_SECONDS) as response:
            return response.status == 200
    except OSError:  # includes URLError, and HTTPError for the 503 case
        return False


def tunnel_becomes_ready():
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(RETRY_SECONDS)
        if tunnel_is_ready():
            return True
    return False


def main():
    ready = tunnel_becomes_ready()
    subprocess.run(
        ["/usr/bin/python3", str(JOBSTATE), "success" if ready else "failure",
         NAME, "--max-age", str(MAX_AGE_SECONDS)],
        check=False,
    )
    code = 0 if ready else 1
    subprocess.run([str(HC_PING), NAME, str(code)], check=False)
    return code


if __name__ == "__main__":
    sys.exit(main())
