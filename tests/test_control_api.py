from datetime import datetime, timedelta, timezone

import watchdog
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
    status = job_status(job_by_id("refurb-digest"))
    assert status["status"] == "no-heartbeat"


def test_jobs_with_jobstate_reuse_watchdog_classify(tmp_home, write_jobstate):
    from control_api import job_status
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"))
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
    status = job_status(job_by_id("hktd-check"))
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
    status = job_status(job_by_id("hktd-check"))
    assert status["duration_seconds"] == 1.5
    assert status["peak_memory_bytes"] == 4096


def test_job_status_without_jobcost_reports_none(tmp_home, write_jobstate):
    from control_api import job_status
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"))
    assert status["duration_seconds"] is None
    assert status["peak_memory_bytes"] is None


def test_get_jobs_endpoint_returns_all_twelve(client):
    resp = client.get("/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == 12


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
