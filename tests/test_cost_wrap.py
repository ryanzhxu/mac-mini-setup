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
