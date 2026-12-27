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
    POST /jobs/<job_id>/run      -> spawns the job's own command, {"started": true}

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
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jobstate
import watchdog
from jobs_registry import JOBS, job_by_id

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_LOG_LINES = 200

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


def job_status(job: dict, disabled: set | None = None) -> dict:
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

    if job["label"] in disabled:
        result["status"] = "off"

    return result


def _tail_lines(log_paths, lines):
    """Return up to the last `lines` lines across a job's log file(s),
    concatenated in declared order. Missing files are skipped, not errors --
    a job that has never run has no log yet, which is normal, not broken.
    """
    collected = []
    for raw_path in log_paths:
        path = Path(raw_path).expanduser()
        try:
            collected.extend(path.read_text(errors="replace").splitlines())
        except OSError:
            continue
    if lines <= 0:
        return []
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
    _send_json(handler, 200, [job_status(job, disabled) for job in JOBS])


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
    """launchctl enable, then bootstrap to actually load it again.

    Only `enable` failing is a real error (502): `bootstrap` on a job that's
    already loaded legitimately returns non-zero and is not a problem, so its
    exit code is ignored, same reasoning as disable/bootout above.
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
    _run_launchctl("bootstrap", "gui/%d" % os.getuid(), str(plist_path))
    # We just enabled it -- pass that directly, same reasoning as disable above.
    _send_json(handler, 200, job_status(job, disabled=set()))


def _handle_job_run(handler, match, query):
    """Spawn the job's own command (its plist's ProgramArguments) detached,
    fire-and-forget -- this does not wait for the job to finish, it only
    starts it. watchdog.LAUNCHAGENT_DIR (not a plain Path.home() call here)
    so tests can point it at a fixture directory instead of the real
    ~/Library/LaunchAgents.
    """
    job = job_by_id(match.group("job_id"))
    if job is None:
        _send_json(handler, 404, {"error": "unknown job"})
        return
    plist_path = watchdog.LAUNCHAGENT_DIR / (job["label"] + ".plist")
    with plist_path.open("rb") as plist_file:
        program_arguments = plistlib.load(plist_file)["ProgramArguments"]
    subprocess.Popen(
        program_arguments,
        cwd=str(Path(program_arguments[0]).parent),
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _send_json(handler, 200, {"started": True})


# (method, compiled path pattern, handler) -- checked in order, first match
# wins. Anchored patterns mean /jobs/<id> and /jobs/<id>/log never collide.
ROUTES = (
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
