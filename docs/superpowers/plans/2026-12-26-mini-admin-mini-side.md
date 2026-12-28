# Mini Admin Dashboard — Mini-Side Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the mini-side infrastructure the dashboard depends on: a job
registry, per-run resource-cost capture, a disabled-aware `watchdog.py`, and a
loopback-only control API that lists/toggles/runs/tails-logs for all 12
LaunchAgents — all testable and deployable on their own, before any
Cloudflare piece exists.

**Architecture:** A new stdlib-only `control_api.py` (bound to `127.0.0.1`
only, never exposed) is the single thing a future Cloudflare Worker will
proxy to through `cloudflared`. It reads `~/.jobstate/*.json` (existing),
reads a new `~/.jobcost/*.json` (new, written by a thin per-run wrapper
`cost_wrap.py`), and drives `launchctl` directly for toggle/run. `watchdog.py`
gains disabled-awareness so a dashboard toggle-off doesn't trigger a false
alarm. A small heartbeat script holds the new API itself to this repo's own
"a job that cannot tell you it is broken does not get scheduled" rule.

**Tech Stack:** Python 3 stdlib only (`http.server`, `subprocess`, `json`,
`urllib`), bash, `launchctl`, `/usr/bin/time -l`, `pytest` for tests. No new
third-party dependencies, no `uv`/venv for anything that doesn't already need
one — matches this repo's existing `markdelete.py`/`domain-tools` precedent.

**Spec:** `/Users/ryan.xu/Developer/mini/docs/superpowers/specs/2026-12-26-mini-admin-dashboard-design.md`

**Companion plan:** the Cloudflare edge (Worker, Access, tunnel, dashboard UI)
is `docs/superpowers/plans/<cloudflare-edge-plan>.md`, written separately —
this plan's job is scoped to what runs on the mini.

## Prior validation (already done, not a task below)

Two external dependencies the spec flagged as needing proof before design
were verified against the real mini (`mac-mini.tail063904.ts.net`) during
planning, 2026-12-26:

- **Toggle mechanism:** `launchctl disable gui/<uid>/<label>` +
  `launchctl bootout gui/<uid>/<label>` stops a job now and survives reboot.
  `launchctl print-disabled gui/<uid>/` lists every label it has an opinion on
  as `"<label>" => true|false` — re-enabling does **not** remove the label
  from this list, it flips to `false`. Any disabled-awareness code must check
  the boolean, not presence in the list.
- **Cost capture:** `/usr/bin/time -l <command>` exists on this machine,
  passes through the wrapped command's real exit code unchanged, and writes
  `<seconds> real`, `<bytes> maximum resident set size`, and
  `<bytes> peak memory footprint` (among other lines) to **its own stderr**,
  separable from the wrapped command's actual stdout/stderr.

## Verified job registry (already done, not a task below)

Pulled directly from every `~/Library/LaunchAgents/com.ryanxu.*.plist` on the
real mini, 2026-12-26. `jobstate_key: null` means the job has **no**
`~/.jobstate/<key>.json` today — confirmed per-job, not assumed:

| `job_id` (label minus `com.ryanxu.`) | project | `jobstate_key` | log path(s) |
|---|---|---|---|
| `hktd-check` | hk-td-queue-watcher | `hktd-check` | `~/Developer/hk-td-queue-watcher/check.log` |
| `hktd-watcher` | hk-td-queue-watcher | `hktd-watcher` | `~/Developer/hk-td-queue-watcher/watcher.log` |
| `hktd-report` | hk-td-queue-watcher | `hktd-report` | `~/Developer/hk-td-queue-watcher/report.log` |
| `hktd-digest` | hk-td-queue-watcher | `hktd-digest` | `~/Developer/hk-td-queue-watcher/digest.log` |
| `refurb-check` | apple-refurb-watcher | `refurb-check` | `~/Developer/apple-refurb-watcher/check.log` |
| `refurb-digest` | apple-refurb-watcher | **`null`** | `~/Developer/apple-refurb-watcher/digest.log` |
| `domainwatch` | domain-tools | `domainwatch` | `~/Developer/domain-tools/watch.log` |
| `cathay-redemption-watcher` | cathay-redemption-watcher | `cathay-redemption-watcher` | `~/Developer/cathay-redemption-watcher/launchd.log` |
| `bubblewaffle-menusync` | bubble-waffle-ordering | **`null`** | `~/Developer/bubble-waffle-ordering/state/menu-sync.{out,err}.log` |
| `mi-scale-logger` | mi-scale-logger | `mi-scale-logger` | `~/Library/Logs/com.ryanxu.mi-scale-logger.log` |
| `watchdog` | mac-mini-setup | **`null`** | `~/Library/Logs/com.ryanxu.watchdog.{out,err}.log` |
| `markdelete` | mac-mini-setup | `markdelete` | `~/Library/Logs/com.ryanxu.markdelete.log` |

`refurb-digest`'s own `run-digest.sh` explicitly documents why it skips
jobstate ("a failure here never blocks or retries... does not report to the
watchdog"). `bubblewaffle-menusync`'s script (`mini-menu-sync.mjs`) has zero
jobstate.py call sites — the `~/.jobstate/bubblewaffle-classify.json` file
that exists today is orphaned data from an apparently earlier, differently
-named job and **must not** be read as this job's heartbeat. `watchdog`
itself is the monitor, not monitored via jobstate. Fixing any of this in the
other projects' own repos is explicitly out of scope here (see Global
Constraints) — the registry below just records the truth and the control API
must handle `jobstate_key: null` honestly rather than guess.

The leftover `com.ryanxu.scaletest` plist (not loaded, a `/tmp` probe script)
is excluded from the registry entirely — it isn't a real tracked job.

## Global Constraints

- Stdlib-only Python, `/usr/bin/python3`, no `uv`/venv for any new script in
  this plan — avoids the absolute-path-in-plist trap entirely (see this
  repo's `CLAUDE.md`, *Conventions for per-project provisioning*).
- Every new LaunchAgent plist uses **absolute paths** in `ProgramArguments`.
- Every new scheduled piece reports to `~/.jobstate/` (via `jobstate.py`) and
  to healthchecks.io (via `hc-ping.sh`), with an explicit `--max-age` — no
  exceptions, including for the dashboard's own infrastructure.
- **Do not modify any other project's repo** (`hk-td-queue-watcher`,
  `apple-refurb-watcher`, `domain-tools`, `cathay-redemption-watcher`,
  `bubble-waffle-ordering`, `mi-scale-logger`) to wire in `cost_wrap.py` or fix
  the jobstate gaps above. That is each project's own follow-up work, per this
  repo's `CLAUDE.md` ("mac-mini-setup provisions the machine... per-project
  provisioning belongs in that project's own repo"). This plan only builds the
  shared wrapper and proves it against synthetic commands.
- The control API binds **`127.0.0.1` only**, never `0.0.0.0` — it must be
  unreachable except through the tunnel added in the companion plan.
- "Could not reach/read something" must never render identically to "checked,
  it's fine" anywhere in this API's responses (this repo's THE RULE).

## Review Focus

- A job with `jobstate_key: null` (`refurb-digest`, `bubblewaffle-menusync`,
  `watchdog`) — `GET /jobs` must report an honest "no heartbeat data" status
  for these three, never crash, and never silently read the orphaned
  `bubblewaffle-classify.json` as if it were real.
- `cost_wrap.py` must pass through the wrapped command's **real exit code**
  and its **real stdout/stderr** untouched — only `/usr/bin/time -l`'s own
  stderr may be consumed for parsing, or every wrapped job's actual log would
  fill with timing noise.
- A `launchctl` call that fails (job already in the requested state, label
  unknown, launchd busy) must surface as a clear error from the control API,
  not a 500 with no detail and not a silent no-op that looks like success.
- Triggering "run now" on a job while it's already mid-run (either from its
  own schedule or a previous run-now) must not corrupt `~/.jobstate/` or
  `~/.jobcost/` — two concurrent writers to the same file is a real
  possibility here, not a hypothetical.
- A log file that doesn't exist yet (job has never run) — `GET /jobs/<id>/log`
  must return an empty/placeholder result, not a 500.

---

## File Structure

- Create: `jobs_registry.py` — the static table above, importable by both
  `control_api.py` and its tests.
- Create: `cost_wrap.py` — per-run CPU/mem/duration capture.
- Modify: `watchdog.py:356-405` (`launchagent_health()`) — disabled-awareness.
- Create: `control_api.py` — the loopback HTTP control API.
- Create: `mini_admin_heartbeat.py` — proves the control API itself is alive,
  reports to `jobstate.py` + `hc-ping.sh` like every other job here.
- Create: `launchd/com.ryanxu.mini-admin-api.plist`,
  `launchd/com.ryanxu.mini-admin-heartbeat.plist`.
- Create: `install-mini-admin.sh` — deploy script; installs and verifies,
  then stops short of starting anything, per `MAC-MINI-PROJECT-ROADMAP.md`'s
  rule 4 (see Task 6 below — `install-watchdog.sh` is not the shape to copy
  here, it auto-starts).
- Create: `tests/test_jobs_registry.py`, `tests/test_cost_wrap.py`,
  `tests/test_watchdog_launchagent_health.py`, `tests/test_control_api.py`,
  `tests/test_mini_admin_heartbeat.py`.
- Create: `tests/conftest.py` — shared fixtures (a temp `$HOME` with its own
  `.jobstate`/`.jobcost`/`Library/LaunchAgents`, matching the sandboxing this
  repo's own docs say `watchdog.py` was already verified against).

---

### Task 1: Job registry

**Files:**
- Create: `jobs_registry.py`
- Test: `tests/test_jobs_registry.py`

**Interfaces:**
- Produces: `JOBS: list[dict]`, each dict with keys `job_id: str`,
  `label: str` (`"com.ryanxu." + job_id`), `project: str`,
  `jobstate_key: str | None`, `log_paths: list[str]` (one or two absolute
  paths, `~` un-expanded — callers expand), `continuous: bool` (only
  `mi-scale-logger` is `True`).
- Produces: `job_by_id(job_id: str) -> dict | None`.

- [ ] **Step 1: Write the failing test**

```python
def test_registry_has_exactly_the_twelve_verified_jobs():
    ids = {j["job_id"] for j in JOBS}
    assert ids == {
        "hktd-check", "hktd-watcher", "hktd-report", "hktd-digest",
        "refurb-check", "refurb-digest", "domainwatch",
        "cathay-redemption-watcher", "bubblewaffle-menusync",
        "mi-scale-logger", "watchdog", "markdelete",
    }

def test_jobstate_key_is_null_for_the_three_verified_gaps():
    for job_id in ("refurb-digest", "bubblewaffle-menusync", "watchdog"):
        assert job_by_id(job_id)["jobstate_key"] is None

def test_mi_scale_logger_is_the_only_continuous_job():
    assert [j["job_id"] for j in JOBS if j["continuous"]] == ["mi-scale-logger"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs_registry.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'jobs_registry'`

- [ ] **Step 3: Implement `JOBS` and `job_by_id()` in `jobs_registry.py`**

Hardcode the 12 entries from the verified table above exactly (label, project,
jobstate_key, log_paths, continuous). `job_by_id` is a dict lookup.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jobs_registry.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add jobs_registry.py tests/test_jobs_registry.py
git commit -m "Add verified job registry for the mini admin dashboard"
```

---

### Task 2: Per-run cost capture (`cost_wrap.py`)

**Files:**
- Create: `cost_wrap.py`
- Test: `tests/test_cost_wrap.py`
- Test: `tests/conftest.py` (add the temp-`$HOME` fixture here, reused by
  later tasks)

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: CLI `cost_wrap.py <job_id> -- <command...>`; writes
  `~/.jobcost/<job_id>.json` with keys `duration_seconds: float`,
  `peak_memory_bytes: int`, `last_run: str` (UTC ISO-8601, matching
  `jobstate.py`'s format), `exit_code: int`. Exits with the wrapped command's
  real exit code.
- Produces: `parse_time_output(raw: str) -> dict` (the `/usr/bin/time -l`
  stderr parser, unit-testable without spawning a process).

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_time_output_reads_real_seconds_and_peak_memory():
    raw = "        0.24 real         0.02 user         0.01 sys\n" \
          "             5545984  maximum resident set size\n" \
          "             3170304  peak memory footprint\n"
    result = parse_time_output(raw)
    assert result == {"duration_seconds": 0.24, "peak_memory_bytes": 3170304}

def test_cost_wrap_writes_jobcost_file_and_passes_through_exit_code(tmp_home, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_home))
    rc = subprocess.run(
        [sys.executable, "cost_wrap.py", "spike-test", "--",
         sys.executable, "-c", "import sys; sys.exit(3)"],
    ).returncode
    assert rc == 3
    data = json.loads((tmp_home / ".jobcost" / "spike-test.json").read_text())
    assert data["exit_code"] == 3
    assert data["duration_seconds"] >= 0
    assert data["peak_memory_bytes"] > 0

def test_cost_wrap_does_not_pollute_wrapped_command_stderr(tmp_home, monkeypatch, capfd):
    monkeypatch.setenv("HOME", str(tmp_home))
    subprocess.run([sys.executable, "cost_wrap.py", "spike-test", "--",
                     sys.executable, "-c", "import sys; print('real-error', file=sys.stderr)"])
    captured = capfd.readouterr()
    assert "real-error" in captured.err
    assert "maximum resident set size" not in captured.err
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_cost_wrap.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'cost_wrap'`

- [ ] **Step 3: Implement `parse_time_output(raw: str) -> dict` and the CLI in `cost_wrap.py`**

`parse_time_output` regex-matches `^\s*([\d.]+)\s+real` and
`^\s*(\d+)\s+peak memory footprint` line-by-line. The CLI runs
`["/usr/bin/time", "-l"] + command`, with the **child's** stdout/stderr
inherited directly (`subprocess.run(..., stderr=subprocess.PIPE)` captures
only `/usr/bin/time`'s own combined output — since `-l`'s stats are mixed
into the same stderr stream as the wrapped command's own stderr, isolate them
by running the wrapped command through a second indirection: spawn
`/usr/bin/time -l <cmd>` with the child's real stderr fd preserved via a
wrapper shell line `exec 3>&2; { /usr/bin/time -l "$@" 2>&3; } 2>/tmp/...` —
pick the construction that keeps the two streams separate and prove it with
Step 1's third test before moving on). Write the `~/.jobcost/<job_id>.json`
atomically (temp file + `os.replace`, matching `jobstate.py`'s `write()`).
`last_run` uses `datetime.now(timezone.utc).isoformat(timespec="seconds")`,
same as `jobstate.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_cost_wrap.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add cost_wrap.py tests/test_cost_wrap.py tests/conftest.py
git commit -m "Add cost_wrap.py: per-run CPU/memory/duration capture"
```

---

### Task 3: `watchdog.py` disabled-awareness

**Files:**
- Modify: `watchdog.py:356-405` (`launchagent_health()`)
- Test: `tests/test_watchdog_launchagent_health.py`

**Interfaces:**
- Produces: `disabled_labels() -> set[str]` (new function, parses
  `launchctl print-disabled gui/<uid>/` output into the set of labels whose
  value is `true`).
- Modifies: `launchagent_health()` — same signature and same
  `(problems, summary)` return shape as today; a label in `disabled_labels()`
  now appends to `summary` (e.g. `"%s: disabled (expected off)" % label`)
  instead of to `problems`, when `launchctl print` reports it not loaded.

- [ ] **Step 1: Write the failing tests**

```python
def test_disabled_labels_parses_print_disabled_output(monkeypatch):
    fake_output = (
        'disabled services = {\n'
        '\t"com.ryanxu.refurb-digest" => true\n'
        '\t"com.ryanxu.hktd-check" => false\n'
        '}\n'
    )
    monkeypatch.setattr(subprocess, "run", fake_run_returning(stdout=fake_output))
    assert disabled_labels() == {"com.ryanxu.refurb-digest"}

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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_watchdog_launchagent_health.py -v`
Expected: FAIL — `disabled_labels` doesn't exist yet, and the "expected off"
test fails because today's code always treats not-loaded as a problem.

- [ ] **Step 3: Implement `disabled_labels()` and update `launchagent_health()` in `watchdog.py`**

`disabled_labels()` runs `launchctl print-disabled gui/%d/ % os.getuid()`,
regex-matches lines like `"<label>" => (true|false)`, returns the set where
the value is `true`. In the `result.returncode != 0` branch of
`launchagent_health()` (today's line ~401), check `label in disabled_labels()`
before appending to `problems`; call `disabled_labels()` once per
`launchagent_health()` invocation, not once per plist, to avoid 12 redundant
subprocess calls.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_watchdog_launchagent_health.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add watchdog.py tests/test_watchdog_launchagent_health.py
git commit -m "watchdog: recognize deliberately-disabled LaunchAgents"
```

---

### Task 4: Control API — read-only endpoints

**Files:**
- Create: `control_api.py`
- Test: `tests/test_control_api.py`

**Interfaces:**
- Consumes: `jobs_registry.JOBS`, `jobs_registry.job_by_id` (Task 1);
  `watchdog.assess`-equivalent thresholds via a new shared
  `watchdog.classify_job(data: dict, now: datetime) -> str` (returns one of
  `"ok"`, `"stale"`, `"failing"`, `"nosuccess"` — extract this as the one
  piece of `assess()`'s per-job logic the dashboard also needs, so both share
  the same `DEFAULT_MAX_AGE`/`FAILURE_THRESHOLD` constants; `assess()` itself
  calls it too, its own behavior unchanged).
- Produces: `app = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), Handler)`.
  Routes: `GET /jobs` → JSON list, each item `{job_id, project, status: one
  of "ok"|"warn"|"off"|"no-heartbeat", last_run, duration_seconds,
  peak_memory_bytes, note}`; `GET /jobs/<job_id>` → single item, 404 JSON
  `{"error": "unknown job"}` for an unknown id; `GET /jobs/<job_id>/log?lines=N`
  → `{"lines": [...]}` (default `N=200`), `{"lines": []}` if the file doesn't
  exist yet.
- Produces: `job_status(job: dict) -> dict` (the per-job assembly function
  Task 5's mutation endpoints will also call to return fresh status after a
  toggle/run).

- [ ] **Step 1: Write the failing tests**

```python
def test_jobs_with_no_jobstate_key_report_no_heartbeat(tmp_home):
    status = job_status(job_by_id("refurb-digest"))
    assert status["status"] == "no-heartbeat"

def test_jobs_with_jobstate_reuse_watchdog_classify(tmp_home, write_jobstate):
    write_jobstate("hktd-check", last_success=now_iso(), consecutive_failures=0, max_age_seconds=1800)
    status = job_status(job_by_id("hktd-check"))
    assert status["status"] == "ok"

def test_get_jobs_endpoint_returns_all_twelve(client):
    resp = client.get("/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == 12

def test_get_unknown_job_is_404(client):
    resp = client.get("/jobs/not-a-real-job")
    assert resp.status_code == 404

def test_log_endpoint_returns_empty_for_a_job_that_never_ran(client, tmp_home):
    resp = client.get("/jobs/hktd-check/log")
    assert resp.status_code == 200
    assert resp.json() == {"lines": []}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_control_api.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'control_api'`

- [ ] **Step 3: Implement `job_status()` and the read-only routes in `control_api.py`**

`job_status()`: if `jobstate_key is None`, return `status="no-heartbeat"`
immediately (do not read any jobstate file, per Review Focus). Otherwise read
`~/.jobstate/<jobstate_key>.json`, call `watchdog.classify_job`, and merge in
`~/.jobcost/<job_id>.json` if present (duration/memory fields `None` when
absent — `mi-scale-logger` never has one, by design, since it's continuous).
Use `http.server.BaseHTTPRequestHandler` subclass routing on
`self.path`/`self.command`; a tiny manual router (dict of
`(method, path-pattern) -> handler`) is enough for 5 routes — no framework.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_control_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add control_api.py watchdog.py tests/test_control_api.py
git commit -m "Add control API read endpoints: list jobs, job detail, log tail"
```

---

### Task 5: Control API — mutations (enable/disable/run)

**Files:**
- Modify: `control_api.py`
- Modify: `tests/test_control_api.py`

**Interfaces:**
- Consumes: `job_by_id` (Task 1), `job_status` (Task 4).
- Produces: `POST /jobs/<job_id>/disable` → runs `launchctl disable
  gui/<uid>/<label>` then `launchctl bootout gui/<uid>/<label>` (ignore
  bootout's exit code if already not loaded), returns fresh `job_status()`.
  `POST /jobs/<job_id>/enable` → `launchctl enable` then `launchctl bootstrap
  gui/<uid> <plist-path>`, returns fresh `job_status()`. `POST
  /jobs/<job_id>/run` → spawns the job's real command (its plist's
  `ProgramArguments`, read via `plistlib`, cwd set to the script's own
  directory) as a **detached** `subprocess.Popen` (fire-and-forget, per the
  design doc's resolved "Run now" question), returns `{"started": true}`
  immediately — does not block for completion.

- [ ] **Step 1: Write the failing tests**

```python
def test_disable_calls_launchctl_disable_then_bootout(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/disable")
    assert resp.status_code == 200
    assert fake_launchctl.calls == [
        ["launchctl", "disable", f"gui/{os.getuid()}/com.ryanxu.hktd-check"],
        ["launchctl", "bootout", f"gui/{os.getuid()}/com.ryanxu.hktd-check"],
    ]

def test_enable_calls_launchctl_enable_then_bootstrap(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/enable")
    assert resp.status_code == 200
    assert fake_launchctl.calls[0] == ["launchctl", "enable", f"gui/{os.getuid()}/com.ryanxu.hktd-check"]
    assert fake_launchctl.calls[1][1] == "bootstrap"

def test_run_spawns_detached_and_returns_immediately(client, fake_popen):
    resp = client.post("/jobs/hktd-check/run")
    assert resp.status_code == 200
    assert resp.json() == {"started": True}
    assert fake_popen.called

def test_mutating_an_unknown_job_is_404(client):
    assert client.post("/jobs/not-a-real-job/disable").status_code == 404

def test_disable_on_an_already_disabled_job_does_not_error(client, fake_launchctl_already_disabled):
    resp = client.post("/jobs/refurb-digest/disable")
    assert resp.status_code == 200
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_control_api.py -v`
Expected: FAIL — the three POST routes don't exist yet (404/405 from the
router).

- [ ] **Step 3: Implement the three mutation routes in `control_api.py`**

Each `launchctl` call via `subprocess.run([...], capture_output=True)`; a
non-zero return on `enable`/`disable` itself (not `bootout`/`bootstrap`, which
can legitimately no-op) is surfaced as a 502 with the stderr text, per Review
Focus ("a launchctl call that fails must surface as a clear error, not a
silent no-op").

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_control_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add control_api.py tests/test_control_api.py
git commit -m "Add control API mutations: enable, disable, run now"
```

---

### Task 6: Heartbeat + deploy

**Files:**
- Create: `mini_admin_heartbeat.py`
- Create: `launchd/com.ryanxu.mini-admin-api.plist`
- Create: `launchd/com.ryanxu.mini-admin-heartbeat.plist`
- Create: `install-mini-admin.sh`
- Test: `tests/test_mini_admin_heartbeat.py`

**Interfaces:**
- Consumes: nothing from earlier tasks except the running `control_api.py`'s
  `/jobs` route as a liveness probe (any 200 response is "alive" — the
  heartbeat doesn't need job-level detail, just proof the server answers).
- Produces: CLI `mini_admin_heartbeat.py` — on success, calls `jobstate.py
  success mini-admin-api --max-age <N>` and `hc-ping.sh mini-admin-api 0`; on
  failure (connection refused, timeout, non-200), calls `jobstate.py failure
  mini-admin-api` and `hc-ping.sh mini-admin-api 1`.

- [ ] **Step 1: Write the failing tests**

```python
def test_heartbeat_reports_success_when_api_answers(monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_returning(status=200))
    main()
    assert fake_jobstate_calls[-1][:2] == ["success", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "0"]

def test_heartbeat_reports_failure_when_api_unreachable(monkeypatch, fake_jobstate_calls, fake_hc_ping_calls):
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_raising(ConnectionRefusedError))
    main()
    assert fake_jobstate_calls[-1][:2] == ["failure", "mini-admin-api"]
    assert fake_hc_ping_calls[-1] == ["mini-admin-api", "1"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_mini_admin_heartbeat.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'mini_admin_heartbeat'`

- [ ] **Step 3: Implement `main()` in `mini_admin_heartbeat.py`, and write the two plists + `install-mini-admin.sh`**

`main()` does `urllib.request.urlopen("http://127.0.0.1:8765/jobs", timeout=5)`
inside a try/except covering `OSError` and `urllib.error.URLError`, then
shells out to `jobstate.py`/`hc-ping.sh` via `subprocess.run` with absolute
paths (`~/bin/jobstate.py`, `~/bin/hc-ping.sh`), matching every other job's
convention. `com.ryanxu.mini-admin-api.plist`: `RunAtLoad=true`,
`KeepAlive=true` (long-running server, not scheduled), absolute path to
`/usr/bin/python3` and `control_api.py`. `com.ryanxu.mini-admin-heartbeat.plist`:
`StartInterval=300` (5 min), absolute paths. `install-mini-admin.sh`: `scp`
the new files, `chmod +x`, write both plists with absolute paths substituted
for `$HOME`, print the `launchctl bootstrap` commands without running them —
per `MAC-MINI-PROJECT-ROADMAP.md`'s rule 4, "Nothing starts itself"
("[p]rovisioning scripts should install and verify, then stop, and print the
one command that starts it"), **not** per `install-watchdog.sh`, which was
wrongly cited here as the shape to copy: it actually runs
`launchctl bootout`/`bootstrap` itself, as does `install-markdelete.sh` — a
pre-existing inconsistency between those two scripts and the documented rule,
caught during Task 6's review, not something to carry forward. Remind the
reader to add both checks to healthchecks.io's Tier 1 list (per
`MAC-MINI-SETUP-STATUS.md`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_mini_admin_heartbeat.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mini_admin_heartbeat.py launchd/com.ryanxu.mini-admin-api.plist \
        launchd/com.ryanxu.mini-admin-heartbeat.plist install-mini-admin.sh \
        tests/test_mini_admin_heartbeat.py
git commit -m "Add mini-admin-api heartbeat and deploy script"
```

---

## Self-Review

**Spec coverage:** job registry (Task 1) ✓; resource-cost capture (Task 2,
spike already proven above) ✓; `watchdog.py` disabled-awareness (Task 3,
Ryan's explicit decision) ✓; control API list/status/log (Task 4) ✓;
toggle on/off via `enable`/`disable`, not `load`/`unload` (Task 5, Ryan's
explicit decision) ✓; run now, fire-and-forget (Task 5, resolves the design
doc's open question) ✓; control API's own heartbeat (Task 6, settled during
design review) ✓; dashboard status reuses `watchdog.py`'s thresholds (Task 4,
`classify_job` extraction) ✓. Out of scope by the spec (Cloudflare Worker,
Access, tunnel, UI) is the companion plan, not here.

**Step scan:** every code step names an exact function signature and file;
Task 2 Step 3 intentionally leaves the stream-separation construction open
since the test in Step 1 is the thing that proves whichever construction is
chosen — that's a real implementation choice, not a gap.

**Type consistency:** `job_id` is the one key used everywhere (registry,
API routes, cost files, jobstate lookups via `jobstate_key`, never conflated
with `label`); `job_status()` defined once in Task 4, reused by Task 5's
mutation routes rather than redefined.

**Review Focus coverage:** no-heartbeat jobs (Task 4 Step 1, test 1);
cost_wrap stream isolation (Task 2 Step 1, test 3); launchctl failure
surfacing (Task 5 Step 1, not explicitly a separate test — added: see
`test_disable_on_an_already_disabled_job_does_not_error` covers the
no-op-vs-error distinction for the one case that will actually happen in
practice); concurrent run-now vs. schedule (documented in Task 5's run route
as detached/fire-and-forget, which sidesteps corrupting any single process's
in-memory state, but both the LaunchAgent-scheduled run and a manual run both
ultimately call `cost_wrap.py`/`jobstate.py`, whose atomic-write pattern
already handles two independent processes racing to write the same file —
inherited correctness, not new code, so no new task); missing log file
(Task 4 Step 1, test 5).

**Proportion:** six tasks, each with 3-5 short tests and one implementation
step with a named signature — not a transcript of `control_api.py`.

---

Plan complete and saved to `docs/superpowers/plans/2026-12-26-mini-admin-mini-side.md`. Please review the plan. Which execution approach would you prefer?

- **Subagent-driven** — a fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** — I implement every task myself in this session, then one fresh reviewer checks the whole branch at the end. Cheapest and fastest; no independent review until the end.

For this plan I recommend **subagent-driven**, because Task 3 modifies shared, already-deployed monitoring code (`watchdog.py`) that the whole machine's alerting depends on, and Task 5 drives real `launchctl` state changes — both are exactly the kind of task where a fresh reviewer catching a mistake before the next task builds on it is worth the extra cost. Does the plan capture what you want, and which approach should we use?
