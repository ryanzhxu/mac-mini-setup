from jobs_registry import JOBS, job_by_id


def test_registry_has_exactly_the_verified_jobs():
    ids = {j["job_id"] for j in JOBS}
    assert ids == {
        "hktd-check", "hktd-watcher", "hktd-report", "hktd-digest",
        "refurb-check", "refurb-digest", "domainwatch",
        "cathay-redemption-watcher", "bubblewaffle-menusync",
        "mi-scale-logger", "watchdog", "markdelete", "ci-watch",
    }


def test_jobstate_key_is_null_for_the_three_verified_gaps():
    for job_id in ("refurb-digest", "bubblewaffle-menusync", "watchdog"):
        assert job_by_id(job_id)["jobstate_key"] is None


def test_mi_scale_logger_is_the_only_continuous_job():
    assert [j["job_id"] for j in JOBS if j["continuous"]] == ["mi-scale-logger"]
