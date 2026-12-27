"""Helper for test_cost_wrap.py: write invalid UTF-8 bytes to real stderr,
then exit with a specific non-zero code.

Writes raw bytes via sys.stderr.buffer (not sys.stderr.write, which would
require a str and force us to pick an encoding) so the child's stderr
contains a byte sequence that is not valid UTF-8 under any circumstance --
reproducing the re-reviewer's exact probe.
"""
import sys

sys.stderr.buffer.write(b"\xff\xfe\x00bad-bytes\n")
sys.stderr.buffer.flush()
sys.exit(7)
