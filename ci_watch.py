#!/usr/bin/env python3
"""Email when a default branch turns red or recovers, across every repo.

GitHub's own failure mail is one per run, never says "fixed", and leaves you to
work out whether anything is still pending. This keeps that list instead: the
state file holds what is red now, mail goes out only when it changes, and the
dashboard shows the same list.

A run that could not look (bad token, GitHub down) raises, leaves the list
alone and records a failure, so the watchdog reports the silence.

    ci_watch.py [--dry-run]

Needs ~/.config/ci-watch/token: a fine-grained token, all repositories,
Actions read-only. Stdlib only, under /usr/bin/python3 (3.9).
"""

import json
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from status_email import make_subject

API = "https://api.github.com"
MAX_AGE_SECONDS = 3600  # 10-minute cadence, tolerating a few missed runs
DASHBOARD = "https://mini.ryanxu.dev"
FAILED = ("failure", "timed_out", "startup_failure")
GREEN = "green"

# Checked in order against the failed step, then the job.
STAGES = (
    ("verify-live", r"\b(production|live|verify-live)\b"),
    ("smoke", r"\b(smoke|boots?)\b"),
    ("test", r"\b(tests?|vitest|pytest|regression|contract)\b"),
    ("lint", r"\b(lint|format)\b"),
    ("deploy", r"\b(deploy|publish)\b"),
    ("build", r"\b(build|compile)\b"),
)

_BEFORE_DEPLOY = "Failed before deploy, so the live version is probably unchanged."
IMPACT = {
    "lint": _BEFORE_DEPLOY,
    "test": _BEFORE_DEPLOY,
    "build": _BEFORE_DEPLOY,
    "smoke": "The app did not start, or a basic path failed.",
    "verify-live": "The live site may be broken. Check it first.",
    "deploy": "The live version may be old or half-updated.",
    "scheduled job": "A scheduled job did not complete.",
    "job": "Open the run to see what broke.",
    "never started": "No step ran. Usually GitHub had no runner, or the workflow file is invalid.",
    "schedule off": "GitHub switched this schedule off. It will not run until you re-enable it.",
}


def state_file():
    return Path.home() / ".config" / "ci-watch" / "state.json"


def stage(job, step, event):
    for text in (step, job):
        for name, pattern in STAGES:
            if re.search(pattern, text, re.IGNORECASE):
                return name
    return "scheduled job" if event == "schedule" else "job"


def _repos(get):
    page = 1
    while True:
        batch = get("/user/repos?affiliation=owner&per_page=100&page=%d" % page)
        yield from (r for r in batch if not r["archived"])
        if len(batch) < 100:
            return
        page += 1


def _describe(get, repo, workflow, run):
    """The red-list entry for one workflow."""
    disabled = workflow["state"] == "disabled_inactivity"
    item = {"repo": repo["name"], "workflow": workflow["name"], "job": "", "step": "",
            "url": "https://github.com/%s/actions" % repo["full_name"], "since": ""}
    if run and run["conclusion"] in FAILED:
        item["url"], item["since"] = run["html_url"], run["created_at"][:10]
        jobs = get("/repos/%s/actions/runs/%d/jobs?per_page=100" % (repo["full_name"], run["id"]))
        for job in jobs["jobs"]:
            if job["conclusion"] in FAILED:
                item["job"] = job["name"]
                item["step"] = next((s["name"] for s in job.get("steps") or []
                                     if s["conclusion"] in FAILED), "")
                break
        ran = any(job.get("steps") for job in jobs["jobs"])
        item["stage"] = stage(item["job"], item["step"], run["event"]) if ran else "never started"
    else:
        item["stage"] = "schedule off"
    item["impact"] = IMPACT["schedule off" if disabled else item["stage"]]
    return item


def scan(get):
    """{key: red entry, GREEN, or None when no run says either way}."""
    found = {}
    for repo in _repos(get):
        base = "/repos/%s/actions/workflows" % repo["full_name"]
        for workflow in get(base + "?per_page=100")["workflows"]:
            if workflow["state"] not in ("active", "disabled_inactivity"):
                continue
            runs = get("%s/%d/runs?branch=%s&status=completed&per_page=10"
                       % (base, workflow["id"], repo["default_branch"]))["workflow_runs"]
            # Cancelled and skipped runs prove nothing, so look past them.
            run = next((r for r in runs if r["event"] != "pull_request"
                        and r["conclusion"] in FAILED + ("success",)), None)
            key = "%s/%d" % (repo["name"], workflow["id"])
            if workflow["state"] == "disabled_inactivity" or (run and run["conclusion"] in FAILED):
                found[key] = _describe(get, repo, workflow, run)
            else:
                found[key] = GREEN if run else None
    return found


def update(previous, found):
    """(red now, newly red, newly fixed)."""
    red, broke, fixed = {}, [], []
    for key, result in found.items():
        if result == GREEN:
            if key in previous:
                fixed.append(previous[key])
        elif result is None:
            if key in previous:
                red[key] = previous[key]
        else:
            red[key] = result
            if key not in previous:
                broke.append(result)
    return red, broke, fixed


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _headline(item):
    if item["stage"] in ("schedule off", "never started"):
        return item["stage"]
    return item["stage"] + " failed"


def compose(red, broke, fixed):
    changed = broke or fixed
    status = "DOWN" if broke else "OK"
    if len(changed) == 1:
        app = _slug(changed[0]["repo"])
        headline = _headline(changed[0]) if broke else "fixed"
    else:
        app = "ci-watch"
        headline = "%d workflows %s" % (len(changed), "red" if broke else "fixed")

    lines = []
    for item in broke:
        where = " / ".join(part for part in (item["job"], item["step"]) if part)
        lines += ["BROKE  %s: %s" % (item["repo"], item["workflow"]),
                  "  %s%s" % (_headline(item), " at %s" % where if where else ""),
                  "  %s" % item["impact"], "  %s" % item["url"], ""]
    lines += ["FIXED  %s: %s" % (i["repo"], i["workflow"]) for i in fixed]
    older = [i for i in red.values() if i not in broke]
    if older:
        lines += ["", "Also still red: %d" % len(older)]
        lines += ["  %s: %s %s" % (i["repo"], _headline(i), i["since"]) for i in older]
    lines += ["", DASHBOARD]
    return make_subject(status, app, "health", headline), "\n".join(lines)


def _load(path):
    try:
        return json.loads(path.read_text())["red"]
    except FileNotFoundError:
        return {}


def run(get, send, path):
    """One pass. Returns the number of red workflows."""
    red, broke, fixed = update(_load(path), scan(get))
    if (broke or fixed) and not send(*compose(red, broke, fixed)):
        raise RuntimeError("could not send mail")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(
        {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "red": red},
        indent=2))
    temporary.replace(path)
    return len(red)


def _github(token):
    def get(path):
        request = urllib.request.Request(
            API + path, headers={"Authorization": "Bearer " + token, "User-Agent": "ci-watch"})
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)

    return get


def _report(outcome, note):
    home_bin = Path.home() / "bin"
    subprocess.run(["/usr/bin/python3", str(home_bin / "jobstate.py"), outcome, "ci-watch",
                    "--max-age", str(MAX_AGE_SECONDS), "--note", note], check=False)
    subprocess.run([str(home_bin / "hc-ping.sh"), "ci-watch",
                    "0" if outcome == "success" else "1"], check=False)


def main(argv):
    dry_run = "--dry-run" in argv
    try:
        token = (Path.home() / ".config" / "ci-watch" / "token").read_text().strip()
        if dry_run:
            red, broke, fixed = update(_load(state_file()), scan(_github(token)))
            if broke or fixed:
                print(*compose(red, broke, fixed), sep="\n\n")
            else:
                print("no change; %d red" % len(red))
            return 0
        import watchdog  # the box's one mail sender and its credentials

        count = run(_github(token), watchdog.send, state_file())
    except Exception as error:  # noqa: BLE001 - any failure to look must be recorded
        print("ci-watch: %s: %s" % (type(error).__name__, error), file=sys.stderr)
        if not dry_run:
            _report("failure", "%s: %s" % (type(error).__name__, error))
        return 1
    _report("success", "%d red" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
