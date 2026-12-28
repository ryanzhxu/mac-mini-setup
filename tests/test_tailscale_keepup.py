"""tailscale_keepup.py must reconnect a stopped Tailscale and say when it can't.

Runs the real script logic and the real jobstate.py against a fake `tailscale`
command and a fake hc-ping.sh, with HOME pointed at a temp directory.
"""
import json
from pathlib import Path

import pytest

import tailscale_keepup as ts

REPO = Path(__file__).resolve().parent.parent


def script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def box(tmp_path, monkeypatch):
    state = tmp_path / "state"
    calls = tmp_path / "calls"
    calls.write_text("")
    # Like the real app binary: from a bare launchd environment it acts as the
    # GUI, not the command line tool, unless TAILSCALE_BE_CLI says otherwise.
    cli = script(tmp_path / "tailscale", '''
[ "$TAILSCALE_BE_CLI" = 1 ] || {{ echo "The Tailscale GUI failed to start"; exit 0; }}
echo "$*" >> {calls}
case "$1" in
  status) printf '{{"BackendState": "%s"}}' "$(cat {state})" ;;
  up) [ -f {stuck} ] || printf Running > {state} ;;
esac
'''.format(calls=calls, state=state, stuck=tmp_path / "stuck"))
    ping = script(tmp_path / "hc-ping.sh", 'echo "$*" >> %s\n' % (tmp_path / "pings"))

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("TAILSCALE_BE_CLI", raising=False)
    monkeypatch.setattr(ts, "TAILSCALE", str(cli))
    monkeypatch.setattr(ts, "JOBSTATE", REPO / "jobstate.py")
    monkeypatch.setattr(ts, "HC_PING", ping)
    monkeypatch.setattr(ts, "RETRY_SECONDS", 0)
    monkeypatch.setattr(ts, "ATTEMPTS", 3)

    class Box:
        def start(self, backend_state, stuck=False):
            state.write_text(backend_state)
            if stuck:
                (tmp_path / "stuck").write_text("")
            return ts.main()

        def commands(self):
            return [line.split()[0] for line in calls.read_text().splitlines()]

        def jobstate(self):
            return json.loads((tmp_path / ".jobstate" / "tailscale.json").read_text())

        def pings(self):
            return (tmp_path / "pings").read_text().split()

    return Box()


def test_reconnects_when_stopped(box):
    assert box.start("Stopped") == 0
    assert box.commands() == ["status", "up", "status"]
    assert box.jobstate()["consecutive_failures"] == 0
    assert box.pings() == ["tailscale", "0"]


def test_leaves_a_connected_tailscale_alone(box):
    assert box.start("Running") == 0
    assert "up" not in box.commands()


def test_reports_failure_when_up_does_not_help(box):
    assert box.start("Stopped", stuck=True) == 1
    assert box.jobstate()["consecutive_failures"] == 1
    assert box.jobstate()["note"] == "Stopped"
    assert box.pings() == ["tailscale", "1"]


def test_does_not_run_up_when_a_login_is_needed(box):
    """`up` would sit waiting for someone to open a sign-in link."""
    assert box.start("NeedsLogin") == 1
    assert "up" not in box.commands()
    assert box.jobstate()["note"] == "NeedsLogin"


def test_missing_command_is_a_failure_not_a_crash(box, monkeypatch):
    monkeypatch.setattr(ts, "TAILSCALE", "/nonexistent/tailscale")
    assert box.start("Running") == 1
    assert box.jobstate()["note"] == "unknown"
