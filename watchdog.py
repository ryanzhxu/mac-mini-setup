#!/usr/bin/env python3
"""Heartbeat watchdog for every scheduled job on this machine.

Reads ~/.jobstate/*.json and emails when something is wrong. Runs hourly.

THE POINT. A scheduled job has four states, and the fourth is the one that
bites: it did not run at all. Nothing inside that job can report that state,
because the job is not running. Only something outside it can. That is this.

DESIGN NOTES, in case a future reader wants to "simplify" one of these away:

- Each job declares its own `max_age_seconds`. The watchdog cannot guess a
  job's cadence, and guessing wrong is worse than useless: too low and it cries
  wolf until it is ignored, too high and a dead job looks healthy for days.
  Default 26h, which covers a daily job with a two-hour grace period.
- Alerts are deduplicated and rate-limited, so a permanently broken job sends a
  few emails rather than one per hour forever. An alert nobody reads is the
  same as no alert.
- A malformed or unreadable state file is an ALERT, never a shrug. "I could not
  look" must never produce the same output as "I looked and all is well."
- There is a daily digest, which is the watchdog watching itself. If the
  watchdog dies, no alert can ever fire -- so the *absence* of the daily email
  is the signal. Silence has to mean something, or it means nothing.

Deliberately stdlib-only and run under /usr/bin/python3, so it keeps working if
uv, a managed Python, or a venv breaks. The thing that tells you everything
else is broken must not share their failure modes.

Usage:
    watchdog.py                # the hourly run
    watchdog.py --dry-run      # print what would be sent, send nothing
    watchdog.py --test-email   # prove the mail path works
    watchdog.py --digest-now   # force the digest, ignoring the schedule
"""

import json
import os
import smtplib
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

STATE_DIR = Path.home() / ".jobstate"
ALERTS_FILE = STATE_DIR / ".watchdog-alerts.json"
LOG_FILE = Path.home() / "Library" / "Logs" / "mac-mini-watchdog.log"
LOG_MAX_BYTES = 1 << 20
LOG_KEEP = 3

# A job that has not succeeded in this long is considered stale, unless its own
# state file overrides it with "max_age_seconds".
DEFAULT_MAX_AGE = 26 * 3600
# Consecutive failures before a *failing* job is escalated. Transient failures
# are normal and should not page anyone; persistent ones should.
FAILURE_THRESHOLD = 3
# Minimum gap between repeat alerts for the same unresolved problem.
REALERT_AFTER = 12 * 3600
# Local hour for the daily digest, and the gap enforced between digests.
DIGEST_HOUR = int(os.environ.get("WATCHDOG_DIGEST_HOUR", "9"))
DIGEST_EVERY = 23 * 3600

KEYCHAIN_SERVICE = "mac-mini-watchdog"
MAIL_TO = os.environ.get("WATCHDOG_MAIL_TO", "ryan.xu282@gmail.com")
MAIL_FROM = os.environ.get("WATCHDOG_MAIL_FROM", MAIL_TO)
SMTP_HOST = os.environ.get("WATCHDOG_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("WATCHDOG_SMTP_PORT", "587"))

HOST = socket.gethostname().split(".")[0]


def log(message):
    """Append one line to the log, rotating it first if it has grown too big."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
            for n in range(LOG_KEEP - 1, 0, -1):
                older = LOG_FILE.with_suffix(".log.%d" % n)
                newer = LOG_FILE.with_suffix(".log.%d" % (n + 1))
                if older.exists():
                    older.replace(newer)
            LOG_FILE.replace(LOG_FILE.with_suffix(".log.1"))
    except OSError:
        pass  # never let log rotation be the reason the watchdog fails
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with LOG_FILE.open("a") as handle:
        handle.write("%s  %s\n" % (stamp, message))


def parse_time(value):
    """Parse an ISO 8601 timestamp, tolerating a trailing Z and naive values."""
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def human(seconds):
    seconds = int(seconds)
    if seconds < 90:
        return "%ds" % seconds
    if seconds < 5400:
        return "%dm" % round(seconds / 60)
    if seconds < 172800:
        return "%.1fh" % (seconds / 3600)
    return "%.1f days" % (seconds / 86400)


def load_alert_memory():
    try:
        return json.loads(ALERTS_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_alert_memory(memory):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = ALERTS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(memory, indent=2, sort_keys=True))
    temporary.replace(ALERTS_FILE)  # atomic: a torn state file is a broken watchdog


def smtp_password():
    """Read the SMTP app password from the login Keychain.

    Kept out of the filesystem on purpose. If it is missing the watchdog must
    fail loudly rather than quietly stop being able to warn anyone.
    """
    try:
        result = subprocess.run(
            ["security", "find-generic-password",
             "-s", KEYCHAIN_SERVICE, "-a", MAIL_FROM, "-w"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "could not run /usr/bin/security: %s" % error
    if result.returncode != 0:
        return None, (
            "no Keychain item %r for account %r. Create one with:\n"
            "  security add-generic-password -s %s -a %s -w '<gmail app password>'"
            % (KEYCHAIN_SERVICE, MAIL_FROM, KEYCHAIN_SERVICE, MAIL_FROM)
        )
    return result.stdout.strip(), None


def send(subject, body, dry_run=False):
    if dry_run:
        print("--- would send ---\nSubject: %s\n\n%s" % (subject, body))
        return True
    password, problem = smtp_password()
    if problem:
        log("CANNOT SEND MAIL: %s" % problem.splitlines()[0])
        print("cannot send mail: %s" % problem, file=sys.stderr)
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = MAIL_FROM
    message["To"] = MAIL_TO
    message.set_content(body)
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(MAIL_FROM, password)
            smtp.send_message(message)
    except Exception as error:                       # noqa: BLE001 - report anything
        log("CANNOT SEND MAIL: %s: %s" % (type(error).__name__, error))
        print("cannot send mail: %s" % error, file=sys.stderr)
        return False
    log("sent mail: %s" % subject)
    return True


def read_jobs():
    """Return (jobs, unreadable). Unreadable files are problems, not absences."""
    jobs, unreadable = [], []
    if not STATE_DIR.is_dir():
        return jobs, unreadable
    for path in sorted(STATE_DIR.glob("*.json")):
        if path.name.startswith("."):
            continue  # the watchdog's own bookkeeping
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as error:
            unreadable.append((path.name, str(error)))
            continue
        data.setdefault("name", path.stem)
        jobs.append((path.stem, data))
    return jobs, unreadable


def assess(jobs, unreadable, now):
    """Classify every job. Returns (problems, healthy) as lists of strings."""
    problems, healthy = [], []

    for filename, error in unreadable:
        problems.append((
            "unreadable:" + filename,
            "%s — state file cannot be parsed: %s" % (filename, error),
        ))

    for key, data in jobs:
        name = data.get("name", key)
        max_age = int(data.get("max_age_seconds") or DEFAULT_MAX_AGE)
        last_success = parse_time(data.get("last_success"))
        last_failure = parse_time(data.get("last_failure"))
        failures = int(data.get("consecutive_failures") or 0)
        note = (data.get("note") or "").strip()

        if last_success is None:
            problems.append((
                "nosuccess:" + key,
                "%s — has never recorded a success (expected at least every %s)"
                % (name, human(max_age)),
            ))
            continue

        age = (now - last_success).total_seconds()
        if age > max_age:
            detail = "%s — last success %s ago, expected every %s" % (
                name, human(age), human(max_age))
            if last_failure and last_failure > last_success:
                detail += "; last attempt FAILED at %s" % last_failure.astimezone()
            else:
                detail += "; no failure recorded either, so it likely DID NOT RUN"
            if note:
                detail += "\n      note: %s" % note
            problems.append(("stale:" + key, detail))
            continue

        if failures >= FAILURE_THRESHOLD:
            detail = "%s — %d consecutive failures (last success %s ago)" % (
                name, failures, human(age))
            if note:
                detail += "\n      note: %s" % note
            problems.append(("failing:" + key, detail))
            continue

        suffix = " (%d recent failure%s)" % (failures, "" if failures == 1 else "s")
        healthy.append("%s — last success %s ago%s" % (
            name, human(age), suffix if failures else ""))

    return problems, healthy


def main():
    dry_run = "--dry-run" in sys.argv
    now = datetime.now(timezone.utc)

    if "--test-email" in sys.argv:
        ok = send("[%s] watchdog test" % HOST,
                  "If you are reading this, the watchdog can reach you.\n"
                  "Sent %s from %s.\n" % (now.astimezone(), HOST), dry_run)
        return 0 if ok else 1

    jobs, unreadable = read_jobs()
    problems, healthy = assess(jobs, unreadable, now)
    memory = load_alert_memory()
    alerts = memory.setdefault("alerts", {})
    sent_anything = False

    # New or still-unresolved problems, rate-limited so a permanent failure does
    # not send 24 emails a day until it is filtered out of existence.
    current = dict(problems)
    due = []
    for key, detail in problems:
        previous = alerts.get(key)
        if previous is None:
            due.append(detail)
        elif now.timestamp() - previous.get("last_sent", 0) > REALERT_AFTER:
            due.append(detail + "\n      (still unresolved; first seen %s)"
                       % datetime.fromtimestamp(
                           previous.get("first_seen", now.timestamp())).strftime(
                               "%Y-%m-%d %H:%M"))
    if due:
        body = "Something on %s needs attention.\n\n" % HOST
        body += "\n".join("  - " + d for d in due)
        body += "\n\nChecked %d job state file%s in %s at %s.\n" % (
            len(jobs), "" if len(jobs) == 1 else "s", STATE_DIR, now.astimezone())
        if send("[%s] %d job problem%s" % (
                HOST, len(due), "" if len(due) == 1 else "s"), body, dry_run):
            sent_anything = True
            for key, _ in problems:
                entry = alerts.setdefault(key, {"first_seen": now.timestamp()})
                entry["last_sent"] = now.timestamp()

    # Recoveries. A problem that silently stops being reported teaches you to
    # distrust the alerts; say so explicitly instead.
    recovered = [key for key in list(alerts) if key not in current]
    if recovered:
        body = "Resolved on %s:\n\n" % HOST
        body += "\n".join("  - " + key for key in recovered)
        body += "\n"
        if send("[%s] %d recovered" % (HOST, len(recovered)), body, dry_run):
            sent_anything = True
            for key in recovered:
                alerts.pop(key, None)

    # The daily digest: the watchdog proving it is itself alive. If this stops
    # arriving, the watchdog is dead and no alert will ever fire again.
    last_digest = memory.get("last_digest", 0)
    force = "--digest-now" in sys.argv
    due_for_digest = (now.timestamp() - last_digest > DIGEST_EVERY
                      and datetime.now().hour == DIGEST_HOUR)
    if force or due_for_digest:
        lines = ["Daily status for %s — %s" % (HOST, now.astimezone().strftime("%Y-%m-%d %H:%M")), ""]
        if problems:
            lines.append("PROBLEMS (%d):" % len(problems))
            lines += ["  - " + d for _, d in problems]
            lines.append("")
        if healthy:
            lines.append("Healthy (%d):" % len(healthy))
            lines += ["  - " + h for h in healthy]
        if not jobs and not unreadable:
            lines.append("No jobs are registered yet. %s is empty." % STATE_DIR)
            lines.append("That is expected until a project installs one.")
        lines += ["", "This digest is the watchdog's own heartbeat. If it stops",
                  "arriving, assume the watchdog is dead and nothing is being",
                  "checked -- that silence is the alert."]
        if send("[%s] daily status: %s" % (
                HOST, "%d problem(s)" % len(problems) if problems else "all clear"),
                "\n".join(lines) + "\n", dry_run):
            sent_anything = True
            memory["last_digest"] = now.timestamp()

    if not dry_run:
        memory["last_run"] = now.timestamp()
        save_alert_memory(memory)

    log("checked %d job(s), %d problem(s), %d unreadable, mail sent: %s" % (
        len(jobs), len(problems), len(unreadable), "yes" if sent_anything else "no"))
    if dry_run and not (due or recovered or force or due_for_digest):
        print("nothing to send. %d job(s), %d problem(s)." % (len(jobs), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
