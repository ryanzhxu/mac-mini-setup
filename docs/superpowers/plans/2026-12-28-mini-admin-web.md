# Mini Admin Dashboard: Web Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A password-protected page at `https://mini.ryanxu.dev` that shows every mini job and can toggle it, run it and read its log, from a phone or laptop with no VPN.

**Architecture:** A Cloudflare Worker serves a static page and an `/api/*` proxy. The proxy reaches the existing control API on the mini through the existing tunnel, at `mini-api.ryanxu.dev`, which Cloudflare Access opens only to the Worker's service token. The browser only ever talks to the Worker.

**Tech Stack:** Cloudflare Workers (plain `.mjs`, no build step), Workers static assets, `node:test` (Node 24), Python 3.9 stdlib and pytest on the mini. No new npm or pip dependencies.

**Spec:** `docs/superpowers/specs/2026-12-26-mini-admin-dashboard-design.md`. UI reference: `design/preview-ops-console-final.png` and `design/preview-job-panel.png` (main checkout).

## Global Constraints

- The mini never accepts a direct inbound connection. `control_api.py` stays bound to `127.0.0.1:8765`.
- The control API has no login of its own, so **Access is its only gate**: create and verify the Access application *before* any DNS record or tunnel ingress points at it.
- "Could not reach the mini" and "the job is fine" must never render the same way.
- One shared plain password, no 2FA. No editing of schedules, plists or job code from the UI.
- Table stays one dense layout on phones and scrolls sideways. Zero corner radius everywhere. Dark "Ops Console" style.
- Infrastructure agents (`mini-admin-api`, `cloudflared-ssh`, the heartbeats, `tailscale-keepup`) never go in `jobs_registry.py`: toggling one from the page would cut the page off.
- Mini code runs under `/usr/bin/python3` (3.9.6), stdlib only.
- Secrets only via `wrangler secret put` (typed by Ryan) and a gitignored `web/.dev.vars`. Never in git, logs or chat.
- **`CLOUDFLARE_API_TOKEN` in the shell is the broad master token and `wrangler` picks it up silently.** Every `wrangler` command in this plan runs with a deploy-only token Ryan creates, never that one.

## Review Focus

1. Mini asleep, tunnel down or service token expired (Access answers with a 302 or HTML): a clear "can't reach the mini" banner, no rows that look live. Tasks 6, 8.
2. A log line or job note containing HTML: shown as text, never run. Task 8.
3. Repeated wrong passwords: throttled with 429. Task 6.
4. "Run now" on a disabled or already running job: a clear refusal or no second copy. Task 3.
5. Another website posting to the API with the user's cookie: 403. Task 6.

## Decisions this plan makes (change them at review)

- Addresses `mini.ryanxu.dev` (page) and `mini-api.ryanxu.dev` (API). Neither resolved on 2026-12-28.
- Session lasts 30 days. Changing `SESSION_SECRET` signs everyone out.
- A fourth status, `NO DATA`, for the three jobs that write no heartbeat. The design only drew OK/WARN/OFF.
- "Run now" is fire-and-forget; the page polls.
- **Run time and memory stay blank ("—") for periodic jobs.** Recording them means editing plists that other repos install and would overwrite. That is a separate change in each of those repos, not part of this plan.

## File Structure

| File | Responsibility |
|---|---|
| `control_api.py` (modify) | Run now via launchd; schedule, enabled, running and live usage fields; bounded log tail |
| `web/wrangler.jsonc`, `web/.gitignore`, `web/.dev.vars.example` | Worker config |
| `web/src/auth.mjs` | Password check and signed session |
| `web/src/mini.mjs` | The only code that calls the mini |
| `web/src/analytics.mjs` | Cloudflare GraphQL query for `bubble-waffle-ordering` |
| `web/src/worker.mjs` | Routing |
| `web/public/{index.html,style.css,app.mjs,view.mjs}` | Page; `view.mjs` is pure and tested, `app.mjs` touches the DOM |
| `web/test/*.test.mjs` | Worker and view tests |
| `.github/workflows/{ci,deploy}.yml` | Tests on PR, deploy on merge (devops.md §2, §5) |

---

### Task 1: GATE, prove a Worker can reach the control API

Nothing else is worth building until this passes. SSH through this tunnel with a service token already works; an HTTP call **from a Worker on the same zone** has never been tried.

**Needs Ryan:** approval for the new Cloudflare resources; creating service token `mini-admin-worker`; typing secrets; a deploy-only API token. Do the tunnel restart from the home network.

**Produces:** `https://mini-api.ryanxu.dev` behind Access; secrets `ACCESS_CLIENT_ID`, `ACCESS_CLIENT_SECRET`.

- [x] **Step 1:** Create the Access application for `mini-api.ryanxu.dev` with one policy: Service Auth, token `mini-admin-worker` only.
- [ ] **Step 2:** On the mini, back up `~/.cloudflared/config.yml`, add ingress `mini-api.ryanxu.dev → http://127.0.0.1:8765` above the catch-all, and run `~/bin/cloudflared tunnel --config ~/.cloudflared/config.yml ingress validate`. Expected: `OK`.
- [ ] **Step 3:** Add the DNS route, then restart with `launchctl kickstart -k gui/$(id -u)/com.ryanxu.cloudflared-ssh`, with a detached timer that restores the backup and restarts again unless a confirmation file appears within 3 minutes. Verify `ssh mini true`, then confirm.
- [ ] **Step 4:** `curl -s -o /dev/null -w "%{http_code}" https://mini-api.ryanxu.dev/jobs` with no token. Expected: 302 or 403, never 200.
- [ ] **Step 5:** Deploy a throwaway Worker on custom domain `mini.ryanxu.dev` that fetches `/jobs` with headers `CF-Access-Client-Id` / `CF-Access-Client-Secret` and `redirect: "manual"`, and returns **only** `{status, contentType}` (it has no password yet, so never the body). Expected: `{"status":200,"contentType":"application/json"}`.
- [x] **Step 6:** Delete the throwaway Worker. Record the result here.

**Result (2026-12-28): PASSED.** A Worker on `mini.ryanxu.dev` got `200 application/json` from `/jobs`. Without a key the hostname answers 302, with a wrong key 401. Access app `6f2f70dc-6d3a-4e21-927c-ee704dc85c0f`; service token `mini-admin-worker` expires 2027-12-28, key file `~/.config/cloudflare/mini-admin-worker-service-token.env` on the MacBook. The test deployed through `wrangler login`; Task 9 still needs a deploy token for CI.

**If Step 5 fails: stop and report.** The alternative (Worker and tunnel joined by a binding instead of a public hostname) is a design change for Ryan to approve.

### Task 2: GATE for the usage panel only, prove the analytics query

The tunnel token was tried on 2026-12-28: `authorization denied`.

**Needs Ryan:** a token with **Account → Account Analytics → Read** only.

**Produces:** the confirmed query and a sample response saved as `web/test/fixtures/analytics.json`, used by Task 7.

- [ ] **Step 1:** Query `workersInvocationsAdaptive` (`scriptName: "bubble-waffle-ordering"`, last 24 h: `sum{requests errors}`, `quantiles{cpuTimeP50 cpuTimeP99}`) on account `d44dbde9f9651ba103e8df4204017aec`. Expected: non-null numbers.
- [ ] **Step 2:** Query `kvOperationsAdaptiveGroups` for write operations on namespaces `186645d465a14d17b40f555b1b317b35` and `2559db57ec094184b6e597e35c5cfeb5`. Expected: a count.
- [ ] **Step 3:** Save the responses as the fixture.

If a query is denied or empty, drop Task 7 and the panel; the rest stands.

**Result 2026-12-28: PASSED.** 65 requests, 0 errors; 13 KV writes on 2026-12-27 and none
yet on the 28th, so an empty KV reply is a real zero. The reply is saved as the fixture.

### Task 3: "Run now" goes through launchd

Today `POST /jobs/<id>/run` starts the command itself: it uses the program's folder as the working directory (`/bin`, `/usr/bin`), ignores the plist's `WorkingDirectory`, discards output so the run never appears in the log, and can start a second copy.

**Files:** Modify `control_api.py` (`_handle_job_run`); test `tests/test_control_api.py`.

**Produces:** `200 {"started": true}`, `409 {"error": "job is disabled"}`, `502 {"error": <stderr>}`.

- [ ] **Step 1:** Replace `test_run_spawns_detached_and_returns_immediately` and the `fake_popen` fixture with:

```python
def test_run_asks_launchd_to_start_the_job(client, fake_launchctl):
    resp = client.post("/jobs/hktd-check/run")
    assert resp.json() == {"started": True}
    target = "gui/%d/com.ryanxu.hktd-check" % os.getuid()
    assert ["launchctl", "kickstart", target] in fake_launchctl.calls

def test_run_refuses_a_disabled_job(client, fake_launchctl, monkeypatch):
    monkeypatch.setattr(watchdog, "disabled_labels", lambda: {"com.ryanxu.hktd-check"})
    resp = client.post("/jobs/hktd-check/run")
    assert resp.status_code == 409
    assert not any(c[1] == "kickstart" for c in fake_launchctl.calls)

def test_run_returns_502_when_launchd_refuses(client, monkeypatch):
    monkeypatch.setattr(control_api.subprocess, "run", _FakeLaunchctl({"kickstart": 1}))
    assert client.post("/jobs/hktd-check/run").status_code == 502
```

- [ ] **Step 2:** `python3 -m pytest tests/test_control_api.py -q`. Expected: the three fail.
- [ ] **Step 3:** Implement with `_run_launchctl("kickstart", target)` (no `-k`, so a running job is left alone). Remove the then-unused `plistlib` / `Popen` code in this handler.
- [ ] **Step 4:** Full suite passes. Commit.

### Task 4: The API returns what the page needs

**Files:** Modify `control_api.py`; test `tests/test_control_api.py`.

**Produces:** each job object keeps its current keys and gains `enabled: bool`, `running: bool`, `schedule: str|null`, `cpu_percent: float|null`, `rss_bytes: int|null`. New functions `schedule_text(plist: dict) -> str | None`, `launchctl_pids() -> dict[str, int | None]`.

- [ ] **Step 1:** Write failing tests:

```python
@pytest.mark.parametrize("plist,text", [
    ({"KeepAlive": True}, "continuous"),
    ({"StartInterval": 3600}, "every 1 h"),
    ({"StartInterval": 1200}, "every 20 min"),
    ({"StartCalendarInterval": {"Hour": 8, "Minute": 15}}, "daily 08:15"),
    ({"StartCalendarInterval": [{"Hour": 1, "Minute": 45}, {"Hour": 2, "Minute": 45}]},
     "daily 01:45, 02:45"),
    ({"StartCalendarInterval": {"Weekday": 0, "Hour": 4, "Minute": 0}}, "Sun 04:00"),
    ({}, None),
])
def test_schedule_text(plist, text):
    assert control_api.schedule_text(plist) == text
```

Plus, with `launchctl list` and `ps` faked: `test_running_job_reports_running_true`; `test_continuous_job_reports_cpu_and_rss` (`ps` output ` 1.5 18000` gives `1.5` and `18432000`); `test_periodic_job_has_null_usage`; `test_disabled_job_reports_enabled_false`; `test_unreadable_plist_gives_null_schedule_not_500`; `test_log_tail_is_capped` (`?lines=999999` on a 3000-line file returns 2000, last line last).

- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. One `launchctl list` per `GET /jobs`, like `disabled_labels` today. `ps -o %cpu=,rss= -p <pid>` only for `continuous` jobs. `_tail_lines` reads backwards from the end of the file instead of loading it whole.
- [ ] **Step 4:** Full suite passes under `python3` and `/usr/bin/python3` imports the module. Commit.
- [ ] **Step 5:** Deploy: `scp control_api.py mini:bin/`, `ssh mini 'launchctl kickstart -k gui/$(id -u)/com.ryanxu.mini-admin-api'`, then check `curl -s http://127.0.0.1:8765/jobs` on the mini shows the new keys.

### Task 5: Password and session

**Files:** Create `web/src/auth.mjs`, `web/test/auth.test.mjs`, `web/.gitignore` (`.dev.vars*`, `!.dev.vars.example`), `web/.dev.vars.example` (names only).

**Produces:** `passwordMatches(given, expected): Promise<boolean>` (compare SHA-256 digests without early exit); `makeSession(secret, nowMs): Promise<string>` as `<expiryMs>.<hmac>`, 30 days; `isValidSession(value, secret, nowMs): Promise<boolean>`.

- [ ] **Step 1:** Failing tests:

```js
test("a fresh session is valid", async () => {
  assert.equal(await isValidSession(await makeSession("k", 0), "k", 1000), true);
});
test("expired, tampered, wrong-key and missing sessions are rejected", async () => {
  const s = await makeSession("k", 0);
  assert.equal(await isValidSession(s, "k", 31 * 864e5), false);
  assert.equal(await isValidSession(s.replace(/^\d+/, "9999999999999"), "k", 0), false);
  assert.equal(await isValidSession(s, "other", 0), false);
  assert.equal(await isValidSession(undefined, "k", 0), false);
});
test("password must match exactly; unset password matches nothing", async () => {
  assert.equal(await passwordMatches("pw", "pw"), true);
  assert.equal(await passwordMatches("pw ", "pw"), false);
  assert.equal(await passwordMatches("", undefined), false);
});
```

- [ ] **Step 2:** `node --test web/test/*.test.mjs`. Expected: FAIL.
- [ ] **Step 3:** Implement with `crypto.subtle`.
- [ ] **Step 4:** Tests pass. Commit.

### Task 6: Worker routes and the proxy to the mini

**Files:** Create `web/src/mini.mjs`, `web/src/worker.mjs`, `web/wrangler.jsonc`, `web/test/worker.test.mjs`.

**Consumes:** Task 5's functions; Task 4's job object.

**Produces:**
- `callMini(env, method, path, fetchImpl = fetch): Promise<Response>`
- Routes: `POST /api/login {password}` (204 + cookie `HttpOnly; Secure; SameSite=Strict; Path=/`, 401, 429), `POST /api/logout`, `GET /api/jobs`, `GET /api/jobs/:id`, `GET /api/jobs/:id/log?lines=`, `POST /api/jobs/:id/{enable,disable,run}`.
- Unreachable: `502 {"error":"mini_unreachable","reason":"timeout"|"network"|"access_denied"|"bad_response"}`. A JSON reply from the mini, including its errors, passes through with its status.

Config: `main: src/worker.mjs`, `assets.directory: ./public`, `workers_dev: false`, `preview_urls: false`, custom domain `mini.ryanxu.dev`, var `MINI_API_ORIGIN`, rate-limit binding `LOGIN_LIMIT` (5 per 60 s, keyed on `CF-Connecting-IP`; check the config shape against current Cloudflare docs).

- [ ] **Step 1:** Failing tests, calling `worker.fetch(request, env)` with a stubbed `globalThis.fetch`:
  - `every /api route but login is 401 without a session, and the mini is not called`
  - `wrong password is 401; a throttled login is 429 before the password is checked`
  - `a POST whose Origin differs from the page is 403`
  - `the service token headers go to the mini and never appear in a response`
  - `an Access 302 is mini_unreachable/access_denied`, `a 502 HTML page is bad_response`, `a thrown fetch is network`, `an abort is timeout`
  - `a 409 JSON reply from the mini passes through`
  - `a path such as /api/jobs/..%2Fx is 404 and not forwarded`
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. `redirect: "manual"`, `AbortSignal.timeout(10000)`, job id restricted to `[a-z0-9-]+`, only the listed routes forwarded.
- [ ] **Step 4:** Tests pass; `wrangler deploy --dry-run` succeeds. Commit.

### Task 7: Cloudflare usage panel data (skip if Task 2 failed)

**Files:** Create `web/src/analytics.mjs`, `web/test/analytics.test.mjs`; modify `web/src/worker.mjs`.

**Produces:** `workerStats(env, nowMs, fetchImpl = fetch): Promise<{requests, errors, kv_writes, cpu_p50_ms, cpu_p99_ms}>`, served at `GET /api/cloudflare`; failure is `502 {"error":"analytics_unavailable"}`. Secret `CF_ANALYTICS_TOKEN`.

- [ ] **Step 1:** Failing tests against the Task 2 fixture: the five numbers match it (CPU converted from microseconds); a GraphQL `errors` reply throws; no traffic gives zeros, not nulls.
- [ ] **Step 2–4:** Fail, implement the confirmed query, pass. Commit.

### Task 8: The page

**Files:** Create `web/public/{index.html,style.css,view.mjs,app.mjs}`, `web/test/view.test.mjs`.

**Consumes:** Task 6 and 7 routes.

**Produces:** `toView(jobs, nowMs) -> {tiles: {jobs, running}, groups: [{project, rows}]}`; row `{id, schedule, statusLabel, lastRun, duration, memory, enabled, running, note}`.

- [ ] **Step 0:** The FigCraft design is the source of truth. Copy `design/` from the main checkout into the branch and commit it (it is in no commit today). Take colours, sizes and fonts from `document.json` inside `design/mini-admin-ops-console.figcraft` (a zip), not by eye. Keep the `mini.admin` header and job/project count, the four stat tiles (Jobs, Running now, CF requests / 24h, CF errors / 24h), the per-project colour bars, the Toggle / StatusPill / RunButton look and the slide-over panel. The login form, unreachable banner and `NO DATA` pill are not drawn there: build them in the same style.
- [ ] **Step 1:** Failing tests: status maps `ok→OK`, `warn→WARN`, `off→OFF`, `no-heartbeat→NO DATA`, and **anything unknown→NO DATA, never OK**; null duration and memory show `—`; continuous job memory comes from `rss_bytes`; `lastRun` reads `2m ago` / `3h ago` / `never`; groups keep registry order; `app.mjs` source contains no `innerHTML` or `insertAdjacentHTML`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement the login form, table, stat tiles, usage panel and slide-over (status, schedule, last run/duration/memory, note, toggle, Run now, 200-line log, "View full log" fetching 2000). All text via `textContent`. Refresh every 30 s while visible. A 401 returns to login. `mini_unreachable` shows a full-width banner and **removes** the rows; a failed usage call blanks only that panel. Disable a button while its request is in flight.
- [ ] **Step 4:** Tests pass. Check in `wrangler dev` at desktop and 390 px widths against the two preview images, including the banner. Commit.

### Task 9: Ship and prove it

**Files:** Create `.github/workflows/ci.yml` (macOS runner: `python3 -m pytest -q`, `node --test web/test/*.test.mjs`), `.github/workflows/deploy.yml` (on push to the integration branch, `web/**`); modify `README.md`.

**Needs Ryan:** `wrangler secret put` for `DASHBOARD_PASSWORD`, `SESSION_SECRET`, `ACCESS_CLIENT_ID`, `ACCESS_CLIENT_SECRET`, `CF_ANALYTICS_TOKEN`; the deploy token as a GitHub secret.

- [ ] **Step 1:** README: URL, how to deploy, secret names, password rotation, service token expiry date.
- [ ] **Step 2:** Deploy.
- [ ] **Step 3:** On a phone on mobile data: log in; all 12 jobs show; toggle `markdelete` off then on (`launchctl print-disabled` agrees each time); Run now on `refurb-digest` adds to its log; a wrong password is refused.
- [ ] **Step 4:** With the API booted out for under 10 minutes (restart it from SSH), the page shows the banner, not rows. Tell Ryan first: it sends a real alert email.
- [ ] **Step 5:** PR, merge when CI is green.
