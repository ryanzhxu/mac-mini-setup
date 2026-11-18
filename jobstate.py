#!/usr/bin/env python3
"""Write the shared heartbeat file that the watchdog reads.

Every scheduled job on this machine records its outcome here, in one agreed
format, so that one watchdog can cover all of them. Projects should call this
rather than hand-rolling the JSON -- the point of a shared convention is that
the watchdog never has to guess.

    jobstate.py success <name> [--max-age SECONDS] [--note TEXT]
    jobstate.py failure <name> [--max-age SECONDS] [--note TEXT]
    jobstate.py show [<name>]

--max-age is how long this job may go without a success before the watchdog
calls it stale. **Set it.** It is the only thing that lets a generic watchdog
tell a healthy hourly job from a dead daily one, and the default of 26h will
quietly hide an hourly job that has been dead since lunch. Pass the job's real
cadence plus a grace period.

Writes are atomic, because a job that crashes mid-write would otherwise leave a
truncated file -- and the watchdog treats an unparseable file as a problem, so
that would turn one failure into two.

Stdlib-only, under /usr/bin/python3 on purpose: the reporting path must not
depend on uv, a managed Python, or any project's venv.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE_DIR = Path.home() / ".jobstate"


def path_for(name):
    safe = "".join(c for c in name if c.isalnum() or c in "-_.")
    if not safe:
        sys.exit("jobstate: unusable job name %r" % name)
    return STATE_DIR / (safe + ".json")


def load(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, data):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__.strip())
    action = argv[1]

    if action == "show":
        names = [argv[2]] if len(argv) > 2 else None
        paths = [path_for(n) for n in names] if names else sorted(
            p for p in STATE_DIR.glob("*.json") if not p.name.startswith("."))
        if not paths:
            print("no job state in %s" % STATE_DIR)
            return 0
        for path in paths:
            print("== %s" % path.name)
            print(json.dumps(load(path), indent=2, sort_keys=True))
        return 0

    if action not in ("success", "failure") or len(argv) < 3:
        sys.exit(__doc__.strip())

    name = argv[2]
    note, max_age = None, None
    rest = argv[3:]
    while rest:
        flag = rest.pop(0)
        if flag == "--note" and rest:
            note = rest.pop(0)
        elif flag == "--max-age" and rest:
            max_age = int(rest.pop(0))
        else:
            sys.exit("jobstate: unexpected argument %r" % flag)

    path = path_for(name)
    data = load(path)
    data["name"] = name
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if action == "success":
        data["last_success"] = now
        data["consecutive_failures"] = 0
    else:
        data["last_failure"] = now
        data["consecutive_failures"] = int(data.get("consecutive_failures") or 0) + 1

    if note is not None:
        data["note"] = note
    if max_age is not None:
        data["max_age_seconds"] = max_age
    data.setdefault("consecutive_failures", 0)

    write(path, data)
    print("%s: %s (%d consecutive failure%s)" % (
        name, action, data["consecutive_failures"],
        "" if data["consecutive_failures"] == 1 else "s"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
