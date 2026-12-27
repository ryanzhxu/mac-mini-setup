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
avoids most of that split without any fd juggling: `-o file` tells `time` to
write its *stats* to `file` instead of stderr. But `-o` does not cover
`time`'s own diagnostic text: per `man time`, "If utility terminated
abnormally, a warning message is output to stderr" unconditionally -- verified
directly on this machine (`/usr/bin/time -l -o f sh -c 'kill -9 $$'`) that
`-o` leaves "time: command terminated abnormally" / "time: signal: ..." (and,
for an exec failure, "time: <path>: No such file or directory") sitting on
the real stderr fd, mixed with any real output the wrapped command itself
managed to write before dying. Every one of those diagnostic lines is
prefixed `"time: "` and none of the child's own output can be mistaken for
`time`'s rusage stats, so stderr is captured via a pipe and replayed to the
real stderr with any line starting with `"time: "` dropped -- the wrapped
command's own stderr content passes through unchanged, just no longer
streamed live (buffered until the process exits). That pipe decodes as text
with `errors="replace"` -- a wrapped command is free to write whatever bytes
it wants to its own stderr (non-UTF-8, truncated multi-byte sequences,
binary diagnostics), and none of that is cost_wrap.py's business to validate;
the real exit code must come through regardless, so invalid bytes become
U+FFFD instead of raising UnicodeDecodeError and losing it.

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


def sanitize_job_id(job_id):
    """Match jobstate.py's path_for(): strip to filename-safe characters only.

    Keeps a malformed job_id (e.g. containing "/") from ever reaching
    Path.write_text() as a nested, non-existent path.
    """
    safe = "".join(c for c in job_id if c.isalnum() or c in "-_.")
    return safe or "unknown"


def forward_filtered_stderr(raw):
    """Write raw to the real stderr, dropping /usr/bin/time's own diagnostic lines.

    `-o` moves `time`'s rusage stats out of stderr, but not the "command
    terminated abnormally" / "signal: ..." warning it prints on a crash or
    signal kill -- that always lands on stderr, prefixed "time: ". Everything
    else is the wrapped command's own output and must pass through unchanged.
    """
    if not raw:
        return
    kept = [line for line in raw.split("\n") if not line.startswith("time: ")]
    sys.stderr.write("\n".join(kept))
    sys.stderr.flush()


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
        completed = subprocess.run(
            ["/usr/bin/time", "-l", "-o", stats_path] + command,
            stderr=subprocess.PIPE, text=True, errors="replace")
        stats = parse_time_output(Path(stats_path).read_text())
    finally:
        os.unlink(stats_path)

    forward_filtered_stderr(completed.stderr)

    data = {
        "duration_seconds": stats["duration_seconds"],
        "peak_memory_bytes": stats["peak_memory_bytes"],
        "exit_code": completed.returncode,
        "last_run": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # The wrapped command's real exit code must survive even if the cost
    # file can't be written (e.g. an unwritable ~/.jobcost) -- never let a
    # bookkeeping failure swallow it.
    try:
        write(COST_DIR / (sanitize_job_id(job_id) + ".json"), data)
    except OSError as exc:
        print("cost_wrap: could not write cost file: %s" % exc, file=sys.stderr)
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
