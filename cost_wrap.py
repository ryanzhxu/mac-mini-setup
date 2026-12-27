#!/usr/bin/env python3
"""Wrap a command, record its duration/peak memory/exit code to ~/.jobcost/<job_id>.json.

    cost_wrap.py <job_id> -- <command...>

A scheduled job's LaunchAgent plist runs this instead of the job's own
command directly, so every run's cost is captured without the job itself
knowing or caring. `/usr/bin/time -l` already measures real time and peak
memory per run; this just gives that data a stable home other tools
(the mini admin dashboard) can read.

The tricky part is `/usr/bin/time -l`'s own stats and the wrapped command's
real stderr naturally land on the same fd, interleaved -- if we captured
combined stderr to parse it, the job's actual error output would get mixed
with timing noise before it ever reached its log file. BSD `/usr/bin/time`
avoids that split without any fd juggling: `-o file` tells `time` to write
its own stats to `file` instead of stderr, leaving the wrapped command's
stdout/stderr completely untouched (inherited straight through to the
caller). Verified directly against this machine's /usr/bin/time.

Writes are atomic (temp file + os.replace), matching jobstate.py's write(),
so a crash mid-write can't leave a truncated/unparseable cost file.

Stdlib-only, under /usr/bin/python3 on purpose -- same reason as jobstate.py.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

COST_DIR = Path.home() / ".jobcost"

REAL_RE = re.compile(r"^\s*([\d.]+)\s+real\b")
PEAK_RE = re.compile(r"^\s*(\d+)\s+peak memory footprint\b")


def parse_time_output(raw):
    """Parse BSD `/usr/bin/time -l` stats text into duration_seconds/peak_memory_bytes."""
    duration_seconds = None
    peak_memory_bytes = None
    for line in raw.splitlines():
        match = REAL_RE.match(line)
        if match:
            duration_seconds = float(match.group(1))
            continue
        match = PEAK_RE.match(line)
        if match:
            peak_memory_bytes = int(match.group(1))
    return {"duration_seconds": duration_seconds, "peak_memory_bytes": peak_memory_bytes}


def write(path, data):
    COST_DIR.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def main(argv):
    if len(argv) < 3 or argv[2] != "--":
        sys.exit(__doc__.strip())
    job_id = argv[1]
    command = argv[3:]
    if not command:
        sys.exit(__doc__.strip())

    stats_fd, stats_path = tempfile.mkstemp(prefix="cost_wrap_", suffix=".time")
    os.close(stats_fd)
    try:
        completed = subprocess.run(["/usr/bin/time", "-l", "-o", stats_path] + command)
        stats = parse_time_output(Path(stats_path).read_text())
    finally:
        os.unlink(stats_path)

    data = {
        "duration_seconds": stats["duration_seconds"],
        "peak_memory_bytes": stats["peak_memory_bytes"],
        "exit_code": completed.returncode,
        "last_run": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    write(COST_DIR / (job_id + ".json"), data)
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
