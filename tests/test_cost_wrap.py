import json
import subprocess
import sys
from pathlib import Path

from cost_wrap import parse_time_output

COST_WRAP = str(Path(__file__).parent.parent / "cost_wrap.py")


def test_parse_time_output_reads_real_seconds_and_peak_memory():
    raw = "        0.24 real         0.02 user         0.01 sys\n" \
          "             5545984  maximum resident set size\n" \
          "             3170304  peak memory footprint\n"
    result = parse_time_output(raw)
    assert result == {"duration_seconds": 0.24, "peak_memory_bytes": 3170304}


def test_cost_wrap_writes_jobcost_file_and_passes_through_exit_code(tmp_home, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_home))
    rc = subprocess.run(
        [sys.executable, COST_WRAP, "spike-test", "--",
         sys.executable, "-c", "import sys; sys.exit(3)"],
    ).returncode
    assert rc == 3
    data = json.loads((tmp_home / ".jobcost" / "spike-test.json").read_text())
    assert data["exit_code"] == 3
    assert data["duration_seconds"] >= 0
    assert data["peak_memory_bytes"] > 0


def test_cost_wrap_does_not_pollute_wrapped_command_stderr(tmp_home, monkeypatch, capfd):
    monkeypatch.setenv("HOME", str(tmp_home))
    subprocess.run([sys.executable, COST_WRAP, "spike-test", "--",
                     sys.executable, "-c", "import sys; print('real-error', file=sys.stderr)"])
    captured = capfd.readouterr()
    assert "real-error" in captured.err
    assert "maximum resident set size" not in captured.err


def test_cost_wrap_filters_time_diagnostics_on_abnormal_termination(tmp_home, monkeypatch, capfd):
    """/usr/bin/time -l's own "command terminated abnormally" / "signal: ..."
    warning is written straight to stderr regardless of -o (per `man time`),
    so a wrapped command that is killed by a signal must still reach the real
    stderr with its own output intact and time's diagnostic lines stripped.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    crash_probe = Path(__file__).parent / "crash_probe.py"
    subprocess.run([sys.executable, COST_WRAP, "spike-test", "--",
                     sys.executable, str(crash_probe)])
    captured = capfd.readouterr()
    assert "crash-error" in captured.err
    assert "time: command terminated abnormally" not in captured.err
    assert "time: signal" not in captured.err


def test_cost_wrap_survives_invalid_utf8_on_wrapped_command_stderr(tmp_home, monkeypatch, capfd):
    """A wrapped command is free to write non-UTF-8 bytes to its own stderr
    (a binary diagnostic dump, a non-ASCII tool, a truncated multi-byte
    sequence). cost_wrap.py pipes that stderr through `text=True` decoding
    to filter out /usr/bin/time's own "time: " diagnostic lines -- strict
    decoding would raise UnicodeDecodeError inside subprocess.run() itself,
    before the OSError guard around the cost-file write even runs, losing
    the wrapped command's real exit code. It must never crash, and the real
    exit code must always come through.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    probe = Path(__file__).parent / "invalid_utf8_probe.py"
    result = subprocess.run([sys.executable, COST_WRAP, "spike-test", "--",
                              sys.executable, str(probe)])
    assert result.returncode == 7
    captured = capfd.readouterr()
    assert "Traceback" not in captured.err
    assert "bad-bytes" in captured.err
    data = json.loads((tmp_home / ".jobcost" / "spike-test.json").read_text())
    assert data["exit_code"] == 7


def test_cost_wrap_sanitizes_unsafe_job_id_and_still_returns_real_exit_code(tmp_home, monkeypatch):
    """A job_id containing "/" must not crash the wrapper (COST_DIR.mkdir()
    only creates ~/.jobcost itself, not nested subdirectories) and, above
    all, must never cause the wrapped command's real exit code to be lost.
    """
    monkeypatch.setenv("HOME", str(tmp_home))
    rc = subprocess.run(
        [sys.executable, COST_WRAP, "bad/job/id", "--",
         sys.executable, "-c", "import sys; sys.exit(3)"],
    ).returncode
    assert rc == 3
    jobcost_files = list((tmp_home / ".jobcost").glob("*.json"))
    assert len(jobcost_files) == 1
    assert "/" not in jobcost_files[0].name
    data = json.loads(jobcost_files[0].read_text())
    assert data["exit_code"] == 3
