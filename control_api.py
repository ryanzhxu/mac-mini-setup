#!/usr/bin/env python3
"""Read-only HTTP control API for the mini admin dashboard.

Serves the state jobs_registry/watchdog/cost_wrap already write -- it does
not collect anything new, just assembles what's on disk into JSON over
loopback HTTP so a dashboard UI doesn't need SSH to see it.

    GET /jobs                    -> [job_status(job), ...] for every job
    GET /jobs/<job_id>           -> job_status(job), 404 if unknown
    GET /jobs/<job_id>/log?lines=N -> {"lines": [...]} tail of its log file(s)
    POST /jobs/<job_id>/disable  -> launchctl disable + bootout, fresh job_status()
    POST /jobs/<job_id>/enable   -> launchctl enable + bootstrap, fresh job_status()
    POST /jobs/<job_id>/run      -> launchctl kickstart, {"started": true}; 409 if disabled

Deliberately stdlib-only (http.server + a tiny manual router), same reason as
watchdog.py and jobstate.py: this must keep working if uv, a managed Python,
or a venv breaks.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.parsers.expat import ExpatError

import jobstate
import ci_watch
import watchdog
from jobs_registry import JOBS, job_by_id

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_LOG_LINES = 200
MAX_LOG_LINES = 2000
# A job told to stop can take a moment to leave launchd, and bootstrap fails
# until it has. Kept well inside the Worker's 10 s patience.
ENABLE_ATTEMPTS = 10
ENABLE_RETRY_SECONDS = 0.5
_WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

# classify_job()'s four problem/ok states collapse to the dashboard's smaller
# status vocabulary -- "off" is handled separately in job_status() below,
# from watchdog.disabled_labels(), not produced here.
_CLASSIFY_TO_STATUS = {
    "ok": "ok",
    "stale": "warn",
    "failing": "warn",
    "nosuccess": "warn",
}


def _latest_timestamp(success, failure):
    """Whichever of two ISO timestamp strings is more recent, tolerating a
    missing value on either side.

    A job that succeeded, then later failed, must report the failure's
    timestamp as its last run -- `success or failure` always picked
    `success` whenever it was truthy, regardless of which actually happened
    more recently, hiding a failure that came after the last success.
    """
    success_time = watchdog.parse_time(success)
    failure_time = watchdog.parse_time(failure)
    if success_time and failure_time:
        return success if success_time >= failure_time else failure
    return success or failure


def schedule_text(plist: dict) -> str | None:
    """The plist's schedule in words, or None if it is a shape not described
    here -- a blank beats a wrong schedule."""
    if plist.get("KeepAlive"):
        return "continuous"
    interval = plist.get("StartInterval")
    if interval:
        if interval % 3600 == 0:
            return "every %d h" % (interval // 3600)
        if interval % 60 == 0:
            return "every %d min" % (interval // 60)
        return "every %d s" % interval
    calendar = plist.get("StartCalendarInterval")
    if not calendar:
        return None
    entries = calendar if isinstance(calendar, list) else [calendar]
    if any("Hour" not in e or "Day" in e or "Month" in e for e in entries):
        return None
    times = ["%02d:%02d" % (e["Hour"], e.get("Minute", 0)) for e in entries]
    if not any("Weekday" in e for e in entries):
        return "daily " + ", ".join(times)
    if not all("Weekday" in e for e in entries):
        return None
    return ", ".join("%s %s" % (_WEEKDAYS[e["Weekday"]], t) for e, t in zip(entries, times))


def _read_plist(job):
    try:
        with (watchdog.LAUNCHAGENT_DIR / (job["label"] + ".plist")).open("rb") as plist_file:
            return plistlib.load(plist_file)
    except (OSError, ValueError, ExpatError):
        return {}


def launchctl_pids() -> dict[str, int | None]:
    """Every loaded label, mapped to its pid if it is running right now."""
    pids = {}
    for line in _run_launchctl("list").stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            pids[parts[2]] = int(parts[0]) if parts[0].isdigit() else None
    return pids


def _live_usage(pid):
    """(cpu percent, resident bytes) of a running process, or (None, None)."""
    result = subprocess.run(["ps", "-o", "%cpu=,rss=", "-p", str(pid)],
                            capture_output=True, text=True, timeout=10)
    try:
        cpu, rss_kb = result.stdout.split()
        return float(cpu), int(rss_kb) * 1024
    except ValueError:
        return None, None


def job_status(job: dict, disabled: set | None = None, pids: dict | None = None) -> dict:
    """Assemble one job's current dashboard status.

    The one place status gets assembled, so both the routes below and Task
    5's mutation endpoints (which return fresh status after a toggle/run)
    share this exact logic instead of duplicating it.

    `disabled` is the set of labels from watchdog.disabled_labels(). Pass it
    in when the caller already computed it (GET /jobs, so a dozen jobs cost
    one `launchctl print-disabled` call instead of twelve); left at the
    default, this computes it itself, which is fine for a single-job caller.

    Jobs with jobstate_key=None (refurb-digest, bubblewaffle-menusync,
    watchdog) never write a heartbeat file by design, so they're reported
    "no-heartbeat" without ever reading a jobstate file. Every other job's
    health comes from watchdog.classify_job() against its own
    ~/.jobstate/<jobstate_key>.json -- the same decision watchdog.py's own
    alerting uses, so the dashboard and the watchdog can never disagree
    about the same job's status. A jobstate_key that has no file yet (job
    provisioned but never run) reads as an empty state dict, which
    classify_job() already treats as "nosuccess" -- no separate case needed.

    A deliberately disabled job (`launchctl disable`, Task 3/5) wins over
    whatever classify_job() would have said: once max_age_seconds elapses
    on a disabled job, classify_job() has no disabled-awareness and would
    call it "stale" -- the exact false-WARN conflation watchdog.py's own
    launchagent_health() exists to prevent on the email path. Checked last,
    so it overrides "no-heartbeat" too.
    """
    if disabled is None:
        disabled = watchdog.disabled_labels()
    if pids is None:
        pids = launchctl_pids()

    job_id = job["job_id"]
    jobstate_key = job["jobstate_key"]

    result = {
        "job_id": job_id,
        "project": job["project"],
        "status": "no-heartbeat",
        "last_run": None,
        "duration_seconds": None,
        "peak_memory_bytes": None,
        "note": None,
    }

    if jobstate_key is not None:
        state_path = Path.home() / ".jobstate" / (jobstate_key + ".json")
        data = jobstate.load(state_path)
        classification = watchdog.classify_job(data, datetime.now(timezone.utc))
        result["status"] = _CLASSIFY_TO_STATUS[classification]
        result["note"] = data.get("note") or None
        result["last_run"] = _latest_timestamp(data.get("last_success"), data.get("last_failure"))

    cost_path = Path.home() / ".jobcost" / (job_id + ".json")
    cost = jobstate.load(cost_path)
    if cost:
        result["duration_seconds"] = cost.get("duration_seconds")
        result["peak_memory_bytes"] = cost.get("peak_memory_bytes")
        if not result["last_run"]:
            result["last_run"] = cost.get("last_run")

    loaded = job["label"] in pids
    if job["label"] in disabled:
        result["status"] = "off"
    elif not loaded:
        # launchd will not run it, however recent its last success -- and
        # watchdog.py emails about exactly this.
        result["status"] = "warn"
        result["note"] = "not loaded in launchd"

    pid = pids.get(job["label"])
    result["enabled"] = loaded and job["label"] not in disabled
    result["running"] = pid is not None
    result["schedule"] = schedule_text(_read_plist(job))
    result["cpu_percent"] = result["rss_bytes"] = None
    # Periodic jobs get per-run figures from cost_wrap; only a continuous one
    # has anything meaningful to sample while you look.
    if job["continuous"] and pid is not None:
        result["cpu_percent"], result["rss_bytes"] = _live_usage(pid)

    return result


def _last_lines(path, count):
    """The last `count` lines, reading back from the end so a large log is
    never loaded whole."""
    with path.open("rb") as log_file:
        position = log_file.seek(0, os.SEEK_END)
        data = b""
        while position > 0 and data.count(b"\n") <= count:
            step = min(65536, position)
            position -= step
            log_file.seek(position)
            data = log_file.read(step) + data
    return data.decode("utf-8", errors="replace").splitlines()[-count:]


def _tail_lines(log_paths, lines):
    """Return up to the last `lines` lines (never more than MAX_LOG_LINES)
    across a job's log file(s), concatenated in declared order. Missing files
    are skipped, not errors -- a job that has never run has no log yet, which
    is normal, not broken.
    """
    lines = min(lines, MAX_LOG_LINES)
    if lines <= 0:
        return []
    collected = []
    for raw_path in log_paths:
        try:
            collected.extend(_last_lines(Path(raw_path).expanduser(), lines))
        except OSError:
            continue
    return collected[-lines:]


def _send_json(handler, status, payload):
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _handle_list_jobs(handler, match, query):
    # One `launchctl print-disabled` call for all twelve jobs, not twelve --
    # computed once here and threaded through, per job_status()'s own
    # docstring on why that matters.
    disabled = watchdog.disabled_labels()
    pids = launchctl_pids()
    _send_json(handler, 200, [job_status(job, disabled, pids) for job in JOBS])


def _handle_job_detail(handler, match, query):
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    _send_json(handler, 200, job_status(job))


def _handle_job_log(handler, match, query):
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    lines = DEFAULT_LOG_LINES
    if "lines" in query:
        try:
            lines = int(query["lines"][0])
        except (ValueError, IndexError):
            lines = DEFAULT_LOG_LINES
    _send_json(handler, 200, {"lines": _tail_lines(job["log_paths"], lines)})


def _handle_ci(handler, match, query):
    # ci_watch.py owns this file. No file yet is "never checked", which the
    # page must not draw as green.
    try:
        data = json.loads(ci_watch.state_file().read_text())
    except (OSError, ValueError):
        data = {"checked_at": None, "red": {}}
    _send_json(handler, 200, data)


def _gui_target(label):
    return "gui/%d/%s" % (os.getuid(), label)


def _run_launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=10)


def _handle_job_disable(handler, match, query):
    """launchctl disable, then bootout -- reboot-persistent off, per the
    design doc (plain unload doesn't survive this box's auto-login resume).

    Only `disable` failing is a real error (502): `bootout` on a job that's
    already not loaded legitimately returns non-zero and is not a problem,
    so its exit code is ignored (see test_disable_on_an_already_disabled_job).
    """
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    target = _gui_target(job["label"])
    disable_result = _run_launchctl("disable", target)
    if disable_result.returncode != 0:
        _send_json(handler, 502, {"error": disable_result.stderr})
        return
    _run_launchctl("bootout", target)
    # We just disabled it -- pass that directly instead of asking launchctl
    # print-disabled again, which would both waste a call and race against
    # launchd's own bookkeeping of the change we just made.
    _send_json(handler, 200, job_status(job, disabled={job["label"]}))


def _handle_job_enable(handler, match, query):
    """launchctl enable, then bootstrap until launchd actually lists the job.

    `bootstrap`'s exit code is not the test: it is non-zero both for a job
    already loaded (fine) and for one still shutting down (not loaded, not
    fine). Whether the label is listed tells them apart.
    """
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    target = _gui_target(job["label"])
    enable_result = _run_launchctl("enable", target)
    if enable_result.returncode != 0:
        _send_json(handler, 502, {"error": enable_result.stderr})
        return
    plist_path = watchdog.LAUNCHAGENT_DIR / (job["label"] + ".plist")
    for attempt in range(ENABLE_ATTEMPTS):
        if attempt:
            time.sleep(ENABLE_RETRY_SECONDS)
        result = _run_launchctl("bootstrap", "gui/%d" % os.getuid(), str(plist_path))
        pids = launchctl_pids()
        if job["label"] in pids:
            # We just enabled it -- pass that directly, same reasoning as disable above.
            _send_json(handler, 200, job_status(job, disabled=set(), pids=pids))
            return
    _send_json(handler, 502, {"error": "job did not load: " + result.stderr.strip()})


def _handle_job_run(handler, match, query):
    """Ask launchd to start the job now, fire-and-forget.

    launchd runs it exactly as it does on schedule -- same working directory,
    environment and log file -- and `kickstart` without -k leaves a job that
    is already running alone instead of starting a second copy.
    """
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    if job["label"] in watchdog.disabled_labels():
        _send_json(handler, 409, {"error": "job is disabled"})
        return
    # kickstart reports success even for a job that is on its way out.
    if job["label"] not in launchctl_pids():
        _send_json(handler, 409, {"error": "job is not loaded"})
        return
    result = _run_launchctl("kickstart", _gui_target(job["label"]))
    if result.returncode != 0:
        _send_json(handler, 502, {"error": result.stderr})
        return
    _send_json(handler, 200, {"started": True})


# (method, compiled path pattern, handler) -- checked in order, first match
# wins. Anchored patterns mean /jobs/<id> and /jobs/<id>/log never collide.
ROUTES = (
    ("GET", re.compile(r"^/ci$"), _handle_ci),
    ("GET", re.compile(r"^/jobs/(?P<job_id>[^/]+)/log$"), _handle_job_log),
    ("GET", re.compile(r"^/jobs/(?P<job_id>[^/]+)$"), _handle_job_detail),
    ("GET", re.compile(r"^/jobs$"), _handle_list_jobs),
    ("POST", re.compile(r"^/jobs/(?P<job_id>[^/]+)/disable$"), _handle_job_disable),
    ("POST", re.compile(r"^/jobs/(?P<job_id>[^/]+)/enable$"), _handle_job_enable),
    ("POST", re.compile(r"^/jobs/(?P<job_id>[^/]+)/run$"), _handle_job_run),
)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        for route_method, pattern, handler in ROUTES:
            if route_method != method:
                continue
            match = pattern.match(parsed.path)
            if match:
                handler(self, match, query)
                return
        _send_json(self, 404, {"error": "not found"})


def build_server(host=HOST, port=PORT):
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    app = build_server()
    app.serve_forever()
