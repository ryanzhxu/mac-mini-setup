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
import plistlib
import shutil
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
# Only our own provisioned agents use this prefix (see mac-mini-setup/README.md),
# so this never trips on an unrelated LaunchAgent some other software installs.
LAUNCHAGENT_DIR = Path.home() / "Library" / "LaunchAgents"
LAUNCHAGENT_PREFIX = "com.ryanxu."

# A job that has not succeeded in this long is considered stale, unless its own
# state file overrides it with "max_age_seconds".
DEFAULT_MAX_AGE = 26 * 3600
# Free-space floor, as a percentage of the boot volume. A full disk does not
# break one job, it breaks every job at once -- and often cannot even write the
# state file that would explain why, so it surfaces as "unreadable" instead.
DISK_MIN_PERCENT = float(os.environ.get("WATCHDOG_DISK_MIN_PERCENT", "10"))
# Consecutive failures before a *failing* job is escalated. Transient failures
# are normal and should not page anyone; persistent ones should.
FAILURE_THRESHOLD = 3
# Minimum gap between repeat alerts for the same unresolved problem.
REALERT_AFTER = 12 * 3600
# Local hour for the daily digest, and the gap enforced between digests.
DIGEST_HOUR = int(os.environ.get("WATCHDOG_DIGEST_HOUR", "9"))
DIGEST_EVERY = 23 * 3600

# One mode-600 file is the single source of truth for both the address and the
# password, so no mailbox is hardcoded here and this file stays safe to push.
#
# WHY NOT THE KEYCHAIN. The login Keychain is locked for SSH sessions
# ("User interaction is not allowed"), so the credential could only ever be set
# or tested from the GUI session -- on a machine whose whole operating model is
# per-command SSH, and where a mute watchdog is the failure we are trying to
# avoid. The security delta is also smaller than it appears: automatic login
# keeps a reversible copy of the account password in /etc/kcpassword, and that
# password is what encrypts the login Keychain, so with FileVault off anyone
# holding this disk gets both. A 0600 file is honest about that rather than
# pretending to a protection this configuration does not provide.
CREDENTIALS_FILE = Path(os.environ.get(
    "WATCHDOG_CREDENTIALS",
    str(Path.home() / ".config" / "mac-mini-watchdog" / "credentials.json")))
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


SETUP_HINT = (
    "no credentials at %s. Create it with (password is not echoed, and never\n"
    "appears in shell history or in an argument list; the stty form works in\n"
    "both zsh and bash, unlike `read -rs -p`):\n"
    "  printf 'app password: '; stty -echo; read -r PW; stty echo; printf '\\n'\n"
    "  ssh mini \"umask 077; mkdir -p ~/.config/mac-mini-watchdog; "
    "cat > ~/.config/mac-mini-watchdog/credentials.json\" <<EOF\n"
    '  {\"address\": \"you@gmail.com\", \"password\": \"$PW\"}\n'
    "  EOF\n"
    "  unset PW" % CREDENTIALS_FILE
)


def smtp_identity():
    """Return (address, password, problem) from the credentials file.

    If this is missing or unusable the watchdog must fail loudly rather than
    quietly stop being able to warn anyone -- a mute watchdog is worse than no
    watchdog, because it looks like coverage.
    """
    try:
        mode = CREDENTIALS_FILE.stat().st_mode
    except OSError:
        return None, None, SETUP_HINT
    if mode & 0o077:
        return None, None, (
            "%s is mode %o; it holds a password and must not be readable by "
            "anyone else. Fix with: chmod 600 %s"
            % (CREDENTIALS_FILE, mode & 0o777, CREDENTIALS_FILE))
    try:
        data = json.loads(CREDENTIALS_FILE.read_text())
        address = str(data["address"]).strip()
        password = str(data["password"]).strip()
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, None, ('%s is unusable (%s). It must be JSON: '
                            '{"address": "...", "password": "..."}'
                            % (CREDENTIALS_FILE, error))
    if not address or not password:
        return None, None, "%s has an empty address or password" % CREDENTIALS_FILE
    return address, password, None


def send(subject, body, dry_run=False):
    if dry_run:
        print("--- would send ---\nSubject: %s\n\n%s" % (subject, body))
        return True
    address, password, problem = smtp_identity()
    if problem:
        log("CANNOT SEND MAIL: %s" % problem.splitlines()[0])
        print("cannot send mail: %s" % problem, file=sys.stderr)
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = address
    message["To"] = os.environ.get("WATCHDOG_MAIL_TO", address)
    message.set_content(body)
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(address, password)
            smtp.send_message(message)
    except Exception as error:                       # noqa: BLE001 - report anything
        log("CANNOT SEND MAIL: %s: %s" % (type(error).__name__, error))
        print("cannot send mail: %s" % error, file=sys.stderr)
        return False
    log("sent mail: %s" % subject)
    return True


def smart_status():
    """The boot disk's SMART status, or None if it cannot be read."""
    try:
        result = subprocess.run(["diskutil", "info", "/"],
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if "SMART Status" in line and ":" in line:
            return line.split(":", 1)[1].strip()
    return None


def host_health():
    """Check the machine itself, not the jobs. Returns (problems, summary).

    The job checks above cannot see the box getting sick, and this one is a
    second-hand 2014 Mac with a single SSD of unknown age and no redundancy --
    everything depends on that one disk. A dying or full disk would otherwise
    show up only as every job failing at once, with no explanation.
    """
    problems, summary = [], []

    try:
        total, _used, free = shutil.disk_usage("/")
        percent = free / total * 100.0
        summary.append("disk: %.0f GB free of %.0f GB (%.1f%%)"
                       % (free / 1e9, total / 1e9, percent))
        if percent < DISK_MIN_PERCENT:
            problems.append((
                "host:disk-space",
                "disk is only %.1f%% free (%.0f GB of %.0f GB), below the %.0f%% "
                "floor — a full disk fails every job at once"
                % (percent, free / 1e9, total / 1e9, DISK_MIN_PERCENT),
            ))
    except OSError as error:
        problems.append(("host:disk-space",
                         "cannot read disk usage for /: %s" % error))

    status = smart_status()
    if status is None:
        # Not alertable: an unavailable reading would otherwise fire hourly
        # forever. It still goes in the digest so it is never simply invisible.
        summary.append("SMART: could not read (reported in digest only)")
    else:
        summary.append("SMART: %s" % status)
        if status.lower() != "verified":
            problems.append((
                "host:smart",
                "SMART status is %r, not 'Verified' — this disk is reporting a "
                "fault and there is no redundancy. Get data off it." % status,
            ))

    return problems, summary


def launchagent_health():
    """Check that every LaunchAgent we installed is actually loaded.

    jobstate.py only ever tells you about a job that got the chance to run.
    A LaunchAgent that was never bootstrapped, or that launchd unloaded after
    a crash, never gets that chance -- so it looks exactly like "no job
    exists yet" unless something checks launchd directly, independent of
    whatever the job itself may or may not have written. This is that check.

    Returns (problems, summary) in the same shape as host_health().
    """
    problems, summary = [], []
    if not LAUNCHAGENT_DIR.is_dir():
        return problems, summary

    for path in sorted(LAUNCHAGENT_DIR.glob(LAUNCHAGENT_PREFIX + "*.plist")):
        try:
            with path.open("rb") as handle:
                label = plistlib.load(handle).get("Label", path.stem)
        except (OSError, ValueError) as error:
            problems.append(("launchagent:" + path.stem,
                             "%s — plist cannot be parsed: %s" % (path.name, error)))
            continue
        try:
            result = subprocess.run(
                ["launchctl", "print", "gui/%d/%s" % (os.getuid(), label)],
                capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as error:
            # Not alertable: we could not even ask the question. Same spirit
            # as the unreadable-SMART-status case -- report it, don't alert
            # hourly on something that may be a transient launchctl hiccup.
            summary.append("%s: could not check launchctl (%s)" % (label, error))
            continue
        if result.returncode == 0:
            summary.append("%s: loaded" % label)
        else:
            problems.append(("launchagent:" + label,
                             "%s — plist is installed at %s but NOT loaded in "
                             "launchctl; it will never run" % (label, path)))
    return problems, summary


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
    host_problems, host_summary = host_health()
    agent_problems, agent_summary = launchagent_health()
    problems = host_problems + agent_problems + problems   # machine, then agents, then jobs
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
        if send("[%s] %d problem%s" % (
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
        lines += ["Host:"] + ["  " + s for s in host_summary] + [""]
        lines += ["LaunchAgents:"] + ["  " + s for s in agent_summary] + [""]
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
