#!/usr/bin/env python3
"""Keep Tailscale connected, and say so when it is not.

The app relaunches at login after a reboot but stays "Stopped", which removes
the second way into a headless box without anything looking broken. Every run
checks the state, runs `tailscale up` if it is stopped, and reports the result
through jobstate.py + hc-ping.sh.

This also reverses a deliberate `tailscale down` on the mini within 5 minutes.
To keep it off: launchctl bootout gui/$(id -u)/com.ryanxu.tailscale-keepup

Stdlib-only under /usr/bin/python3, like the other heartbeats.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

TAILSCALE = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
NAME = "tailscale"
MAX_AGE_SECONDS = 900  # 5-minute cadence plus grace
TIMEOUT_SECONDS = 30
ATTEMPTS = 6  # the app may still be starting when this runs at login
RETRY_SECONDS = 10

JOBSTATE = Path.home() / "bin" / "jobstate.py"
HC_PING = Path.home() / "bin" / "hc-ping.sh"


def tailscale(*args):
    """The command's stdout, or "" if it could not run or hung."""
    # The app binary is also the CLI, and guesses which from its environment.
    # Under launchd it guesses GUI and prints nothing useful without this.
    env = dict(os.environ, TAILSCALE_BE_CLI="1")
    try:
        return subprocess.run(
            [TAILSCALE, *args], stdout=subprocess.PIPE, universal_newlines=True,
            env=env, timeout=TIMEOUT_SECONDS, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def backend_state():
    try:
        return json.loads(tailscale("status", "--json"))["BackendState"]
    except (ValueError, KeyError, TypeError):
        return "unknown"


def connect():
    """Return the last state seen; "Running" means connected."""
    state = backend_state()
    for _ in range(ATTEMPTS):
        if state == "Running":
            break
        # Only "Stopped": `up` on a logged-out client waits for a sign-in.
        if state == "Stopped":
            tailscale("up")
        time.sleep(RETRY_SECONDS)
        state = backend_state()
    return state


def main():
    state = connect()
    code = 0 if state == "Running" else 1
    subprocess.run(
        ["/usr/bin/python3", str(JOBSTATE), "failure" if code else "success",
         NAME, "--max-age", str(MAX_AGE_SECONDS), "--note", state],
        check=False,
    )
    subprocess.run([str(HC_PING), NAME, str(code)], check=False)
    return code


if __name__ == "__main__":
    sys.exit(main())
