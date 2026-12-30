import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ciView, toView, usageView } from "../public/view.mjs";

const NOW = Date.parse("2026-12-28T12:00:00Z");
const job = (over = {}) => ({
  job_id: "hktd-check", project: "hk-td-queue-watcher", status: "ok",
  last_run: "2026-12-28T11:58:00+00:00", duration_seconds: null, peak_memory_bytes: null,
  note: null, enabled: true, running: false, schedule: "every 1 h",
  cpu_percent: null, rss_bytes: null, ...over,
});
const row = (over) => toView([job(over)], NOW).groups[0].rows[0];

test("status labels, and anything unknown is NO DATA, never OK", () => {
  for (const [status, label] of [
    ["ok", "OK"], ["warn", "WARN"], ["off", "OFF"], ["no-heartbeat", "NO DATA"],
    ["surprise", "NO DATA"], [undefined, "NO DATA"], ["toString", "NO DATA"],
  ]) {
    assert.equal(row({ status }).statusLabel, label, String(status));
  }
});

test("figures that were not recorded show a dash", () => {
  const r = row({ schedule: null });
  assert.deepEqual([r.duration, r.memory, r.schedule], ["—", "—", "—"]);
});

test("recorded duration and peak memory are formatted", () => {
  const r = row({ duration_seconds: 1.234, peak_memory_bytes: 38 * 1048576 });
  assert.deepEqual([r.duration, r.memory], ["1.2s", "38 MB"]);
  assert.equal(row({ duration_seconds: 42.4 }).duration, "42s");
});

test("the continuous job shows live memory and says it is running", () => {
  const r = row({ schedule: "continuous", running: true, rss_bytes: 18 * 1048576 });
  assert.deepEqual([r.memory, r.lastRun], ["18 MB", "running"]);
});

test("last run reads as an age", () => {
  assert.equal(row().lastRun, "2m ago");
  assert.equal(row({ last_run: "2026-12-28T11:59:30+00:00" }).lastRun, "just now");
  assert.equal(row({ last_run: "2026-12-28T09:00:00+00:00" }).lastRun, "3h ago");
  assert.equal(row({ last_run: "2026-12-23T12:00:00+00:00" }).lastRun, "5d ago");
  assert.equal(row({ last_run: null }).lastRun, "never");
  assert.equal(row({ last_run: "nonsense" }).lastRun, "never");
});

test("jobs group by project in the order given, with the design's colours", () => {
  const view = toView([
    job(), job({ job_id: "refurb-check", project: "apple-refurb-watcher", running: true }),
    job({ job_id: "hktd-digest" }), job({ job_id: "new", project: "something-new" }),
  ], NOW);
  assert.deepEqual(view.groups.map((g) => [g.project, g.color, g.rows.map((r) => r.id)]), [
    ["hk-td-queue-watcher", "#3b82f6", ["hktd-check", "hktd-digest"]],
    ["apple-refurb-watcher", "#f97316", ["refurb-check"]],
    ["something-new", "#9ca3af", ["new"]],
  ]);
  assert.deepEqual(view.tiles, { jobs: 4, running: 1, projects: 3 });
});

test("usage figures format, and are dashes when unavailable", () => {
  assert.deepEqual(usageView({ requests: 1284, errors: 2, kv_writes: 340, cpu_p50_ms: 4, cpu_p99_ms: 38 }),
    { requests: "1,284", errors: "2", kvWrites: "340 / 1,000", cpu: "4 ms / 38 ms" });
  assert.deepEqual(usageView(null), { requests: "—", errors: "—", kvWrites: "—", cpu: "—" });
});

test("the page never builds HTML from data", () => {
  const source = readFileSync(new URL("../public/app.mjs", import.meta.url), "utf8");
  assert.doesNotMatch(source, /innerHTML|outerHTML|insertAdjacentHTML|document\.write/);
});

test("a job that writes no heartbeat does not claim it never ran", () => {
  assert.equal(row({ status: "no-heartbeat", last_run: null }).lastRun, "—");
  assert.equal(row({ status: "off", last_run: null }).lastRun, "never");
  assert.equal(row({ status: "no-heartbeat", last_run: "2026-12-28T11:58:00+00:00" }).lastRun, "2m ago");
});

const red = { "w/7": { repo: "widget", workflow: "CI", stage: "deploy", impact: "Old or half-updated.", since: "2026-12-01", url: "https://github.com/me/widget/actions" } };

test("red workflows are listed with stage, impact and link", () => {
  const { note, rows } = ciView({ checked_at: "2026-12-28T11:55:00+00:00", red }, NOW);
  assert.equal(note, "1 red on main · checked 5m ago");
  assert.deepEqual(rows, [{ repo: "widget", workflow: "CI", stage: "deploy", impact: "Old or half-updated.", since: "2026-12-01", url: "https://github.com/me/widget/actions" }]);
});

test("green is only claimed from a recent check", () => {
  assert.equal(ciView({ checked_at: "2026-12-28T11:55:00+00:00", red: {} }, NOW).note, "Every default branch is green · checked 5m ago");
  for (const data of [null, { checked_at: null, red: {} }, { checked_at: "2026-12-28T09:00:00+00:00", red: {} }]) {
    assert.match(ciView(data, NOW).note, /unknown/);
  }
});
