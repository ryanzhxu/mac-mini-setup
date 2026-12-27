import plistlib
import subprocess

import pytest

import watchdog
from watchdog import disabled_labels, launchagent_health


def fake_run_returning(stdout="", returncode=0):
    """A stand-in for subprocess.run that ignores its arguments and always
    returns the same canned result -- enough to drive the two call sites
    under test (`launchctl print` and `launchctl print-disabled`) without
    touching the real launchctl."""
    def _run(*args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=returncode, stdout=stdout)
    return _run


@pytest.fixture
def tmp_launchagent_dir(tmp_path, monkeypatch):
    """One provisioned plist on disk (com.ryanxu.refurb-digest), simulated as
    not currently loaded in launchctl -- the shared starting point for both
    the disabled-is-expected test and the genuinely-broken test below. Each
    test then supplies its own `disabled_labels()` to decide which of those
    two outcomes should follow.
    """
    plist_path = tmp_path / "com.ryanxu.refurb-digest.plist"
    plist_path.write_bytes(plistlib.dumps({"Label": "com.ryanxu.refurb-digest"}))
    monkeypatch.setattr(watchdog, "LAUNCHAGENT_DIR", tmp_path)
    monkeypatch.setattr(subprocess, "run", fake_run_returning(returncode=1))
    return tmp_path


def test_disabled_labels_parses_print_disabled_output(monkeypatch):
    fake_output = (
        'disabled services = {\n'
        '\t"com.ryanxu.refurb-digest" => true\n'
        '\t"com.ryanxu.hktd-check" => false\n'
        '}\n'
    )
    monkeypatch.setattr(subprocess, "run", fake_run_returning(stdout=fake_output))
    assert disabled_labels() == {"com.ryanxu.refurb-digest"}


def test_disabled_labels_returns_empty_set_when_launchctl_is_unreachable(monkeypatch):
    def _raise(*args, **kwargs):
        raise OSError("launchctl not found")
    monkeypatch.setattr(subprocess, "run", _raise)
    assert disabled_labels() == set()


def test_launchagent_health_treats_disabled_job_as_expected_off(tmp_launchagent_dir, monkeypatch):
    # one plist on disk, not loaded, AND in disabled_labels()
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: {"com.ryanxu.refurb-digest"})
    problems, summary = launchagent_health()
    assert problems == []
    assert any("disabled" in line for line in summary)


def test_launchagent_health_still_flags_a_job_thats_unloaded_and_not_disabled(tmp_launchagent_dir, monkeypatch):
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: set())
    problems, summary = launchagent_health()
    assert any("NOT loaded" in detail for _, detail in problems)
