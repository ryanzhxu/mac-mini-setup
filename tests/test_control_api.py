import os
import plistlib
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from jobs_registry import JOBS

import control_api
import watchdog
from conftest import _Response
from jobs_registry import job_by_id


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def test_jobs_with_no_jobstate_key_report_no_heartbeat(tmp_home, monkeypatch):
    """refurb-digest has jobstate_key=None, so job_status() never reads
    ~/.jobstate -- but it unconditionally reads ~/.jobcost/<job_id>.json
    regardless of jobstate_key, so $HOME must still be patched to tmp_home
    here or this reads the real machine's ~/.jobcost.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    from control_api import job_status
    status = job_status(job_by_id("refurb-digest"), disabled=set())
    assert status["status"] == "no-heartbeat"


def test_jobs_with_jobstate_reuse_watchdog_classify(tmp_home, write_jobstate):
    from control_api import job_status
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["status"] == "ok"


def test_jobstate_missing_file_reports_warn_not_crash(tmp_home, monkeypatch):
    """A job with a jobstate_key that has never written a state file yet
    (freshly provisioned, never run) must not 500 -- it's just not healthy
    yet, same "nosuccess" classification watchdog.py gives an absent file.

    hktd-check has a real jobstate_key (not None), so job_status() reads
    ~/.jobstate/hktd-check.json -- $HOME must be patched to tmp_home here,
    same as every other test that exercises that read path, or this would
    read the real machine's ~/.jobstate instead of the sandbox.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    from control_api import job_status
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["status"] == "warn"


def test_classify_job_stale_when_last_success_older_than_max_age():
    now = datetime.now(timezone.utc)
    data = {
        "last_success": (now - timedelta(seconds=7200)).isoformat(timespec="seconds"),
        "max_age_seconds": 3600,
        "consecutive_failures": 0,
    }
    assert watchdog.classify_job(data, now) == "stale"


def test_classify_job_failing_when_consecutive_failures_at_threshold():
    now = datetime.now(timezone.utc)
    data = {
        "last_success": now.isoformat(timespec="seconds"),
        "max_age_seconds": 3600,
        "consecutive_failures": watchdog.FAILURE_THRESHOLD,
    }
    assert watchdog.classify_job(data, now) == "failing"


def test_job_status_merges_jobcost_fields(tmp_home, write_jobstate, write_jobcost):
    from control_api import job_status
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    write_jobcost("hktd-check", duration_seconds=1.5, peak_memory_bytes=4096, last_run=now_iso())
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["duration_seconds"] == 1.5
    assert status["peak_memory_bytes"] == 4096


# --- I1: last_run must be whichever of last_success/last_failure is
# actually more recent, not last_success whenever it's merely truthy -----

def test_last_run_reports_the_later_failure_when_it_comes_after_success(tmp_home, write_jobstate):
    """A job that succeeded at T, then failed at T+1h, must report the
    failure's timestamp -- `last_success or last_failure` always picked
    last_success whenever truthy, hiding a failure that happened after it.
    classify_job still reports "ok" here (consecutive_failures=1 is below
    FAILURE_THRESHOLD), so last_run is the only place this would surface.
    """
    from control_api import job_status
    now = datetime.now(timezone.utc)
    earlier_success = (now - timedelta(hours=1)).isoformat(timespec="seconds")
    later_failure = now.isoformat(timespec="seconds")
    write_jobstate(
        "hktd-check",
        last_success=earlier_success,
        last_failure=later_failure,
        consecutive_failures=1,
        max_age_seconds=1800,
    )
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["last_run"] == later_failure


def test_last_run_falls_back_to_only_last_success(tmp_home, write_jobstate):
    from control_api import job_status
    only_success = now_iso()
    write_jobstate("hktd-check", last_success=only_success, consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["last_run"] == only_success


def test_last_run_falls_back_to_only_last_failure(tmp_home, write_jobstate):
    """A job that has only ever failed (never a recorded success) still
    needs a last_run -- classify_job reports "nosuccess" here, but the
    dashboard should still show when the one attempt that happened, happened.
    """
    from control_api import job_status
    only_failure = now_iso()
    write_jobstate("hktd-check", last_failure=only_failure, consecutive_failures=1, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["last_run"] == only_failure


def test_job_status_without_jobcost_reports_none(tmp_home, write_jobstate):
    from control_api import job_status
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"), disabled=set())
    assert status["duration_seconds"] is None
    assert status["peak_memory_bytes"] is None


# --- C2: a disabled job must report "off", never the false WARN -------
#
# classify_job() has no disabled-awareness: once a deliberately-disabled
# job's stale state file ages past max_age_seconds, it returns "stale",
# which _CLASSIFY_TO_STATUS maps to "warn" -- indistinguishable from a
# genuinely broken job. job_status() must catch this before it reaches the
# dashboard, the same way watchdog.py's launchagent_health() already does
# on the email path.

def test_job_status_disabled_job_reports_off_not_warn(tmp_home, write_jobstate, monkeypatch):
    from control_api import job_status
    job = job_by_id("hktd-check")
    stale_success = (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat(timespec="seconds")
    write_jobstate("hktd-check", last_success=stale_success, consecutive_failures=0, max_age_seconds=1800)
    # Would classify as "stale" -> "warn" if job_status() did not check
    # disabled state first. monkeypatching watchdog.disabled_labels (rather
    # than passing `disabled=` directly) exercises job_status()'s own
    # default-computation path, not just the override argument.
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: {job["label"]})
    status = job_status(job)
    assert status["status"] == "off"


def test_get_jobs_calls_disabled_labels_exactly_once_not_per_job(client, monkeypatch):
    """GET /jobs lists every job. disabled_labels() shells out to
    `launchctl print-disabled` -- it must be called once for the whole
    response, not once per job, the same way watchdog.py's own
    launchagent_health() already does it.
    """
    calls = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(control_api.subprocess, "run", fake_run)
    resp = client.get("/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == len(JOBS)
    print_disabled_calls = [c for c in calls if len(c) > 1 and c[1] == "print-disabled"]
    assert len(print_disabled_calls) == 1


def test_get_jobs_endpoint_returns_every_job(client):
    resp = client.get("/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == len(JOBS)


def test_get_job_detail_returns_single_item(client):
    resp = client.get("/jobs/hktd-check")
    assert resp.status_code == 200
    body = resp.json()
    assert body["job_id"] == "hktd-check"
    assert body["project"] == "hk-td-queue-watcher"


def test_get_unknown_job_is_404(client):
    resp = client.get("/jobs/not-a-real-job")
    assert resp.status_code == 404
    assert resp.json() == {"error": "unknown job"}


def test_log_endpoint_returns_empty_for_a_job_that_never_ran(client, tmp_home):
    resp = client.get("/jobs/hktd-check/log")
    assert resp.status_code == 200
    assert resp.json() == {"lines": []}


def test_log_endpoint_tails_an_existing_log_file(client, tmp_home):
    log_path = tmp_home / "Developer" / "hk-td-queue-watcher" / "check.log"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("\n".join("line %d" % n for n in range(1, 11)) + "\n")
    resp = client.get("/jobs/hktd-check/log?lines=3")
    assert resp.status_code == 200
    assert resp.json() == {"lines": ["line 8", "line 9", "line 10"]}


def test_log_endpoint_for_unknown_job_is_404(client):
    resp = client.get("/jobs/not-a-real-job/log")
    assert resp.status_code == 404


# --- Task 5: mutation routes (enable/disable/run) -----------------------
#
# conftest's `client` fixture only supports GET (Task 4 had no POST routes).
# Everything below is defined locally in this file, not added to conftest.py,
# to keep Task 5's changes confined to control_api.py and this test file:
# a POST-capable client override, and fakes for subprocess.run/Popen so
# these tests can never invoke a real launchctl or spawn a real process.

class _PostCapableClient:
    """Same tiny urllib wrapper as conftest's _Client, extended with
    .post()."""

    def __init__(self, base_url):
        self.base_url = base_url

    def get(self, path):
        return self._request("GET", path)

    def post(self, path):
        return self._request("POST", path)

    def _request(self, method, path):
        request = urllib.request.Request(self.base_url + path, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return _Response(resp.status, resp.read())
        except urllib.error.HTTPError as error:
            return _Response(error.code, error.read())


@pytest.fixture
def client(tmp_home, monkeypatch):
    """Overrides conftest's `client` fixture for this module only, adding
    POST support. Otherwise identical: a real control_api server on an
    OS-assigned loopback port, $HOME patched to tmp_home first.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    from control_api import build_server

    server = build_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield _PostCapableClient("http://127.0.0.1:%d" % port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


_REAL_PIDS = control_api.launchctl_pids
_ALL_LOADED = {job["label"]: None for job in control_api.JOBS}


@pytest.fixture(autouse=True)
def _all_jobs_loaded(monkeypatch):
    monkeypatch.setattr(control_api, "launchctl_pids", lambda: dict(_ALL_LOADED))
    monkeypatch.setattr(control_api, "ENABLE_RETRY_SECONDS", 0, raising=False)


class _FakeLaunchctl:
    """Stands in for subprocess.run wherever control_api calls
    `launchctl ...`. Records every call's full argv list and returns a
    canned CompletedProcess per subcommand (default returncode 0) -- every
    enable/disable/bootout/bootstrap call in these tests goes through this,
    never a real subprocess.
    """

    def __init__(self, exit_codes=None):
        self.calls = []
        self.exit_codes = exit_codes or {}

    def __call__(self, args, **kwargs):
        self.calls.append(list(args))
        subcommand = args[1]
        returncode = self.exit_codes.get(subcommand, 0)
        return subprocess.CompletedProcess(
            args, returncode, stdout="", stderr="boom" if returncode else "")


@pytest.fixture
def fake_launchctl(monkeypatch):
    """All launchctl subcommands succeed (returncode 0) -- the happy path."""
    fake = _FakeLaunchctl()
    monkeypatch.setattr(control_api.subprocess, "run", fake)
    return fake


@pytest.fixture
def fake_launchctl_already_disabled(monkeypatch):
    """`disable` succeeds (it's idempotent), `bootout` fails because the job
    was already not loaded -- must not surface as an error, per the brief.
    """
    fake = _FakeLaunchctl(exit_codes={"bootout": 1})
    monkeypatch.setattr(control_api.subprocess, "run", fake)
    return fake


@pytest.fixture
def fake_launchctl_disable_fails(monkeypatch):
    """`disable` itself fails -- this one must surface as a real error."""
    fake = _FakeLaunchctl(exit_codes={"disable": 1})
    monkeypatch.setattr(control_api.subprocess, "run", fake)
    return fake


@pytest.fixture
def fake_launchctl_enable_fails(monkeypatch):
    """`enable` itself fails -- this one must surface as a real error."""
    fake = _FakeLaunchctl(exit_codes={"enable": 1})
    monkeypatch.setattr(control_api.subprocess, "run", fake)
    return fake


def test_disable_calls_launchctl_disable_then_bootout(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/disable")
    assert resp.status_code == 200
    # later calls only read state back for the response
    assert fake_launchctl.calls[:2] == [
        ["launchctl", "disable", "gui/%d/com.ryanxu.hktd-check" % os.getuid()],
        ["launchctl", "bootout", "gui/%d/com.ryanxu.hktd-check" % os.getuid()],
    ]


def test_enable_calls_launchctl_enable_then_bootstrap(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/enable")
    assert resp.status_code == 200
    assert fake_launchctl.calls[0] == ["launchctl", "enable", "gui/%d/com.ryanxu.hktd-check" % os.getuid()]
    assert fake_launchctl.calls[1][1] == "bootstrap"


def test_run_asks_launchd_to_start_the_job(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/run")
    assert resp.json() == {"started": True}
    target = "gui/%d/com.ryanxu.hktd-check" % os.getuid()
    assert ["launchctl", "kickstart", target] in fake_launchctl.calls


def test_run_refuses_a_disabled_job(client, fake_launchctl, monkeypatch):
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: {"com.ryanxu.hktd-check"})
    resp = client.post("/jobs/hktd-check/run")
    assert resp.status_code == 409
    assert resp.json() == {"error": "job is disabled"}
    assert not any(c[1] == "kickstart" for c in fake_launchctl.calls)


def test_run_returns_502_when_launchd_refuses(client, monkeypatch):
    monkeypatch.setattr(control_api.subprocess, "run", _FakeLaunchctl({"kickstart": 1}))
    assert client.post("/jobs/hktd-check/run").status_code == 502


def test_mutating_an_unknown_job_is_404(client):
    assert client.post("/jobs/not-a-real-job/disable").status_code == 404


def test_enabling_an_unknown_job_is_404(client):
    assert client.post("/jobs/not-a-real-job/enable").status_code == 404


def test_running_an_unknown_job_is_404(client):
    assert client.post("/jobs/not-a-real-job/run").status_code == 404


def test_disable_on_an_already_disabled_job_does_not_error(client, fake_launchctl_already_disabled):
    resp = client.post("/jobs/refurb-digest/disable")
    assert resp.status_code == 200


def test_disable_returns_502_when_launchctl_disable_itself_fails(client, fake_launchctl_disable_fails):
    resp = client.post("/jobs/hktd-check/disable")
    assert resp.status_code == 502
    # bootout must never run if disable itself failed
    assert fake_launchctl_disable_fails.calls == [
        ["launchctl", "disable", "gui/%d/com.ryanxu.hktd-check" % os.getuid()],
    ]


def test_enable_returns_502_when_launchctl_enable_itself_fails(client, fake_launchctl_enable_fails):
    resp = client.post("/jobs/hktd-check/enable")
    assert resp.status_code == 502
    # bootstrap must never run if enable itself failed
    assert fake_launchctl_enable_fails.calls == [
        ["launchctl", "enable", "gui/%d/com.ryanxu.hktd-check" % os.getuid()],
    ]


# -- fields the dashboard page needs -------------------------------------

@pytest.mark.parametrize("plist,text", [
    ({"KeepAlive": True}, "continuous"),
    ({"StartInterval": 3600}, "every 1 h"),
    ({"StartInterval": 1200}, "every 20 min"),
    ({"StartCalendarInterval": {"Hour": 8, "Minute": 15}}, "daily 08:15"),
    ({"StartCalendarInterval": [{"Hour": 1, "Minute": 45}, {"Hour": 2, "Minute": 45}]},
     "daily 01:45, 02:45"),
    ({"StartCalendarInterval": {"Weekday": 0, "Hour": 4, "Minute": 0}}, "Sun 04:00"),
    # no Hour means "every hour", which the shapes above would mislabel
    ({"StartCalendarInterval": {"Minute": 5}}, None),
    ({}, None),
])
def test_schedule_text(plist, text):
    assert control_api.schedule_text(plist) == text


@pytest.fixture
def fake_box(monkeypatch, tmp_path):
    """launchctl list, ps and the LaunchAgents folder, all faked."""
    agents = tmp_path / "Agents"
    agents.mkdir()
    (agents / "com.ryanxu.hktd-check.plist").write_bytes(
        plistlib.dumps({"Label": "com.ryanxu.hktd-check", "StartInterval": 3600}))
    (agents / "com.ryanxu.domainwatch.plist").write_text("<plist><!-- a -- b --></plist>")
    monkeypatch.setattr(watchdog, "LAUNCHAGENT_DIR", agents)

    listing = ("PID\tStatus\tLabel\n"
               "123\t0\tcom.ryanxu.hktd-check\n"
               "-\t0\tcom.ryanxu.domainwatch\n"
               "57\t-15\tcom.ryanxu.mi-scale-logger\n")

    def fake_run(args, **kwargs):
        out = ""
        if args[0] == "ps":
            out = "  1.5 18000\n"
        elif args[1] == "list":
            out = listing
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    monkeypatch.setattr(control_api.subprocess, "run", fake_run)
    monkeypatch.setattr(control_api, "launchctl_pids", _REAL_PIDS)


def test_running_and_schedule_come_from_launchd(client, fake_box):
    job = client.get("/jobs/hktd-check").json()
    assert (job["running"], job["schedule"], job["enabled"]) == (True, "every 1 h", True)
    assert client.get("/jobs/domainwatch").json()["running"] is False


def test_continuous_job_reports_cpu_and_rss(client, fake_box):
    job = client.get("/jobs/mi-scale-logger").json()
    assert (job["cpu_percent"], job["rss_bytes"]) == (1.5, 18432000)


def test_periodic_job_has_null_usage(client, fake_box):
    job = client.get("/jobs/hktd-check").json()
    assert (job["cpu_percent"], job["rss_bytes"]) == (None, None)


def test_disabled_job_reports_enabled_false(client, fake_box, monkeypatch):
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: {"com.ryanxu.hktd-check"})
    assert client.get("/jobs/hktd-check").json()["enabled"] is False


def test_unreadable_plist_gives_null_schedule_not_500(client, fake_box):
    resp = client.get("/jobs/domainwatch")
    assert resp.status_code == 200
    assert resp.json()["schedule"] is None


def test_log_tail_is_capped(client, tmp_home):
    log_dir = tmp_home / "Developer" / "hk-td-queue-watcher"
    log_dir.mkdir(parents=True)
    (log_dir / "check.log").write_text(
        "".join("line %d %s\n" % (i, "x" * 100) for i in range(3000)))
    lines = client.get("/jobs/hktd-check/log?lines=999999").json()["lines"]
    assert len(lines) == 2000
    assert lines[0].startswith("line 1000 ")
    assert lines[-1].startswith("line 2999 ")


# -- a job launchd has dropped must not look healthy -----------------------

def test_a_job_launchd_has_not_loaded_is_warn_and_off(client, write_jobstate, monkeypatch):
    write_jobstate("hktd-check", last_success=now_iso(), max_age_seconds=900)
    monkeypatch.setattr(control_api, "launchctl_pids", dict)
    job = client.get("/jobs/hktd-check").json()
    assert (job["status"], job["enabled"], job["note"]) == ("warn", False, "not loaded in launchd")


def test_enable_retries_until_the_job_is_actually_loaded(client, fake_launchctl, monkeypatch):
    answers = [{}, {}, {"com.ryanxu.hktd-check": None}]
    monkeypatch.setattr(control_api, "launchctl_pids",
                        lambda: answers.pop(0) if len(answers) > 1 else answers[0])
    resp = client.post("/jobs/hktd-check/enable")
    assert (resp.status_code, resp.json()["enabled"]) == (200, True)
    assert len([c for c in fake_launchctl.calls if c[1] == "bootstrap"]) == 3


def test_enable_reports_502_when_the_job_never_loads(client, fake_launchctl, monkeypatch):
    monkeypatch.setattr(control_api, "launchctl_pids", dict)
    resp = client.post("/jobs/hktd-check/enable")
    assert resp.status_code == 502
    assert "did not load" in resp.json()["error"]


def test_run_refuses_a_job_that_is_not_loaded(client, fake_launchctl, monkeypatch):
    monkeypatch.setattr(control_api, "launchctl_pids", dict)
    resp = client.post("/jobs/hktd-check/run")
    assert (resp.status_code, resp.json()) == (409, {"error": "job is not loaded"})
    assert not any(c[1] == "kickstart" for c in fake_launchctl.calls)
