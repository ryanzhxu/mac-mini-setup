"""Guards against the C1 class of bug: code that imports fine under
pytest's interpreter but crashes under the real one.

The mac mini's /usr/bin/python3 (and this MacBook's) is 3.9.6. pytest here
typically runs under a much newer Python, so a module using 3.10+-only
syntax (PEP 604 `X | Y` annotations, `match`/`case`, ...) can pass the whole
suite and still crash-loop the instant it is deployed -- exactly what
happened to jobs_registry.py's `def job_by_id(job_id: str) -> dict | None`.

Shells out to the literal path /usr/bin/python3, not sys.executable, since
the entire point is testing the production interpreter, not whatever
interpreter pytest itself happens to run under.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
PRODUCTION_PYTHON = "/usr/bin/python3"

MODULES = ["control_api", "cost_wrap", "mini_admin_heartbeat", "jobs_registry", "watchdog", "ci_watch"]


@pytest.mark.skipif(
    not Path(PRODUCTION_PYTHON).exists(),
    reason="%s not present on this machine" % PRODUCTION_PYTHON,
)
@pytest.mark.parametrize("module_name", MODULES)
def test_module_imports_under_the_real_production_interpreter(module_name):
    result = subprocess.run(
        [PRODUCTION_PYTHON, "-c", "import %s" % module_name],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, (
        "%s failed to import under %s (a NEWER interpreter such as %s would "
        "not catch this):\n%s" % (module_name, PRODUCTION_PYTHON, sys.executable, result.stderr)
    )
