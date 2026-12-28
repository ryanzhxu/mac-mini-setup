"""Tests for mini_admin_heartbeat.py -- the scheduled job that polls
control_api.py's own /jobs route and reports the result through jobstate.py
and hc-ping.sh, since the long-running API can't report on itself.

Never calls jobstate.py/hc-ping.sh or the network for real: subprocess.run
and urllib.request.urlopen are both monkeypatched.
"""

import subprocess
import urllib.error
import urllib.request

import pytest

import mini_admin_heartbeat


class _FakeResponse:
    """Stand-in for the context manager urlopen() returns."""

    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def fake_urlopen_returning(status):
    def _fake_urlopen(url, timeout=None):
        return _FakeResponse(status)
    return _fake_urlopen


def fake_urlopen_raising(exc):
    """exc may be an exception class (instantiated with no args) or an
    already-built exception instance (raised as-is)."""
    def _fake_urlopen(url, timeout=None):
        raise exc() if isinstance(exc, type) else exc
    return _fake_urlopen


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch):
    monkeypatch.setattr(mini_admin_heartbeat, "RETRY_SECONDS", 0, raising=False)


@pytest.fixture
def _fake_subprocess(monkeypatch):
    """Patches mini_admin_heartbeat's subprocess.run and sorts every call
    into "jobstate" (python3 .../jobstate.py ...) or "hc_ping"
    (.../hc-ping.sh ...) buckets, since a single test calls both.
    """
    calls = {"jobstate": [], "hc_ping": []}

    def fake_run(args, **kwargs):
        if args[0] == "/usr/bin/python3" and args[1].endswith("jobstate.py"):
            calls["jobstate"].append(list(args[2:]))
        elif args[0].endswith("hc-ping.sh"):
            calls["hc_ping"].append(list(args[1:]))
        else:
            raise AssertionError("unexpected subprocess.run call: %r" % (args,))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(mini_admin_heartbeat.subprocess, "run", fake_run)
    return calls


@pytest.fixture
def fake_jobstate_calls(_fake_subprocess):
    return _fake_subprocess["jobstate"]


@pytest.fixture
def fake_hc_ping_calls(_fake_subprocess):
    return _fake_subprocess["hc_ping"]


def test_heartbeat_reports_success_when_api_answers(
        monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_returning(status=200))

    mini_admin_heartbeat.main()

    assert fake_jobstate_calls[-1][:2] == ["success", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "0"]


def test_heartbeat_reports_failure_when_api_unreachable(
        monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_raising(ConnectionRefusedError))

    mini_admin_heartbeat.main()

    assert fake_jobstate_calls[-1][:2] == ["failure", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "1"]


def test_heartbeat_reports_failure_on_non_200(
        monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_returning(status=500))

    mini_admin_heartbeat.main()

    assert fake_jobstate_calls[-1][:2] == ["failure", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "1"]


def test_heartbeat_reports_failure_on_url_error(
        monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(
        urllib.request, "urlopen",
        fake_urlopen_raising(urllib.error.URLError("timed out")))

    mini_admin_heartbeat.main()

    assert fake_jobstate_calls[-1][:2] == ["failure", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "1"]


def test_heartbeat_waits_for_an_api_that_is_still_starting(
        monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    answers = [ConnectionRefusedError(), ConnectionRefusedError(), _FakeResponse(200)]

    def fake_urlopen(url, timeout=None):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert mini_admin_heartbeat.main() == 0

    assert [c[0] for c in fake_jobstate_calls] == ["success"]
    assert fake_hc_ping_calls == [["mini-admin-api", "0"]]
