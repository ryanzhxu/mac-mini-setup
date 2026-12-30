"""
Verified registry of 12 LaunchAgent jobs on the mac-mini.
Pulled directly from ~/Library/LaunchAgents/com.ryanxu.*.plist on 2026-12-26.
"""

from __future__ import annotations

JOBS = [
    {
        "job_id": "hktd-check",
        "label": "com.ryanxu.hktd-check",
        "project": "hk-td-queue-watcher",
        "jobstate_key": "hktd-check",
        "log_paths": ["~/Developer/hk-td-queue-watcher/check.log"],
        "continuous": False,
    },
    {
        "job_id": "hktd-watcher",
        "label": "com.ryanxu.hktd-watcher",
        "project": "hk-td-queue-watcher",
        "jobstate_key": "hktd-watcher",
        "log_paths": ["~/Developer/hk-td-queue-watcher/watcher.log"],
        "continuous": False,
    },
    {
        "job_id": "hktd-report",
        "label": "com.ryanxu.hktd-report",
        "project": "hk-td-queue-watcher",
        "jobstate_key": "hktd-report",
        "log_paths": ["~/Developer/hk-td-queue-watcher/report.log"],
        "continuous": False,
    },
    {
        "job_id": "hktd-digest",
        "label": "com.ryanxu.hktd-digest",
        "project": "hk-td-queue-watcher",
        "jobstate_key": "hktd-digest",
        "log_paths": ["~/Developer/hk-td-queue-watcher/digest.log"],
        "continuous": False,
    },
    {
        "job_id": "refurb-check",
        "label": "com.ryanxu.refurb-check",
        "project": "apple-refurb-watcher",
        "jobstate_key": "refurb-check",
        "log_paths": ["~/Developer/apple-refurb-watcher/check.log"],
        "continuous": False,
    },
    {
        "job_id": "refurb-digest",
        "label": "com.ryanxu.refurb-digest",
        "project": "apple-refurb-watcher",
        "jobstate_key": None,
        "log_paths": ["~/Developer/apple-refurb-watcher/digest.log"],
        "continuous": False,
    },
    {
        "job_id": "domainwatch",
        "label": "com.ryanxu.domainwatch",
        "project": "domain-tools",
        "jobstate_key": "domainwatch",
        "log_paths": ["~/Developer/domain-tools/watch.log"],
        "continuous": False,
    },
    {
        "job_id": "cathay-redemption-watcher",
        "label": "com.ryanxu.cathay-redemption-watcher",
        "project": "cathay-redemption-watcher",
        "jobstate_key": "cathay-redemption-watcher",
        "log_paths": ["~/Developer/cathay-redemption-watcher/launchd.log"],
        "continuous": False,
    },
    {
        "job_id": "bubblewaffle-menusync",
        "label": "com.ryanxu.bubblewaffle-menusync",
        "project": "bubble-waffle-ordering",
        "jobstate_key": None,
        "log_paths": [
            "~/Developer/bubble-waffle-ordering/state/menu-sync.out.log",
            "~/Developer/bubble-waffle-ordering/state/menu-sync.err.log",
        ],
        "continuous": False,
    },
    {
        "job_id": "mi-scale-logger",
        "label": "com.ryanxu.mi-scale-logger",
        "project": "mi-scale-logger",
        "jobstate_key": "mi-scale-logger",
        "log_paths": ["~/Library/Logs/com.ryanxu.mi-scale-logger.log"],
        "continuous": True,
    },
    {
        "job_id": "ci-watch",
        "label": "com.ryanxu.ci-watch",
        "project": "mac-mini-setup",
        "jobstate_key": "ci-watch",
        "log_paths": ["~/Library/Logs/com.ryanxu.ci-watch.log"],
        "continuous": False,
    },
    {
        "job_id": "watchdog",
        "label": "com.ryanxu.watchdog",
        "project": "mac-mini-setup",
        "jobstate_key": None,
        "log_paths": [
            "~/Library/Logs/com.ryanxu.watchdog.out.log",
            "~/Library/Logs/com.ryanxu.watchdog.err.log",
        ],
        "continuous": False,
    },
    {
        "job_id": "markdelete",
        "label": "com.ryanxu.markdelete",
        "project": "mac-mini-setup",
        "jobstate_key": "markdelete",
        "log_paths": ["~/Library/Logs/com.ryanxu.markdelete.log"],
        "continuous": False,
    },
]


def job_by_id(job_id: str) -> dict | None:
    """Look up a job by its ID. Returns the job dict or None if not found."""
    for job in JOBS:
        if job["job_id"] == job_id:
            return job
    return None
