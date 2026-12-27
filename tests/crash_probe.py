"""Helper for test_cost_wrap.py: write to real stderr, then die by signal.

A plain `sys.exit(N)` doesn't trigger /usr/bin/time's "command terminated
abnormally" warning -- only an actual signal kill does -- so this is a
separate script rather than an inline `-c` one-liner.
"""
import os
import sys

sys.stderr.write("crash-error\n")
sys.stderr.flush()
os.kill(os.getpid(), 9)
