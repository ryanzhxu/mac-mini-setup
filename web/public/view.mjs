// Turns the API's job list into exactly what the page shows. No DOM here.

const STATUS = new Map([["ok", "OK"], ["warn", "WARN"], ["off", "OFF"]]);

const PROJECT_COLORS = new Map([
  ["hk-td-queue-watcher", "#3b82f6"],
  ["apple-refurb-watcher", "#f97316"],
  ["domain-tools", "#22c55e"],
  ["cathay-redemption-watcher", "#a855f7"],
  ["bubble-waffle-ordering", "#ec4899"],
  ["mi-scale-logger", "#06b6d4"],
  ["mac-mini-setup", "#9ca3af"],
]);

const DASH = "—";

function age(iso, nowMs) {
  const then = Date.parse(iso ?? "");
  if (Number.isNaN(then)) return "never";
  const minutes = Math.floor((nowMs - then) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)}h ago`;
  return `${Math.floor(minutes / 1440)}d ago`;
}

const seconds = (s) => (s == null ? DASH : `${s < 10 ? s.toFixed(1) : Math.round(s)}s`);
const megabytes = (b) => (b == null ? DASH : `${Math.round(b / 1048576)} MB`);

// A job that writes no heartbeat has no record to read: blank, not "never".
function lastRun(job, continuous, nowMs) {
  if (continuous && job.running) return "running";
  if (job.status === "no-heartbeat" && !job.last_run) return DASH;
  return age(job.last_run, nowMs);
}

function toRow(job, nowMs) {
  const continuous = job.schedule === "continuous";
  return {
    id: job.job_id,
    project: job.project,
    schedule: job.schedule ?? DASH,
    statusLabel: STATUS.get(job.status) ?? "NO DATA",
    lastRun: lastRun(job, continuous, nowMs),
    duration: seconds(job.duration_seconds),
    memory: megabytes(continuous ? job.rss_bytes : job.peak_memory_bytes),
    enabled: job.enabled === true,
    running: job.running === true,
    note: job.note ?? "",
  };
}

export function toView(jobs, nowMs) {
  const groups = new Map();
  for (const job of jobs) {
    if (!groups.has(job.project)) {
      groups.set(job.project, { project: job.project, color: PROJECT_COLORS.get(job.project) ?? "#9ca3af", rows: [] });
    }
    groups.get(job.project).rows.push(toRow(job, nowMs));
  }
  return {
    tiles: { jobs: jobs.length, running: jobs.filter((j) => j.running).length, projects: groups.size },
    groups: [...groups.values()],
  };
}

// ci_watch.py runs every 10 minutes; an hour without it means the list is old.
const CI_STALE_MS = 3600000;

export function ciView(data, nowMs) {
  const checked = Date.parse(data?.checked_at ?? "");
  const rows = Object.values(data?.red ?? {}).map(({ repo, workflow, stage, impact, since, url }) =>
    ({ repo, workflow, stage, impact, since, url }));
  if (Number.isNaN(checked)) return { note: "CI status unknown", rows };
  const when = `checked ${age(data.checked_at, nowMs)}`;
  if (nowMs - checked > CI_STALE_MS) return { note: `CI status unknown · last ${when}`, rows };
  const summary = rows.length ? `${rows.length} red on main` : "Every default branch is green";
  return { note: `${summary} · ${when}`, rows };
}

// KV's free-plan allowance of writes per day, shown as the design draws it.
const KV_WRITE_LIMIT = 1000;

export function usageView(stats) {
  if (!stats) return { requests: DASH, errors: DASH, kvWrites: DASH, cpu: DASH };
  const n = (value) => value.toLocaleString("en-US");
  return {
    requests: n(stats.requests),
    errors: n(stats.errors),
    kvWrites: `${n(stats.kv_writes)} / ${n(KV_WRITE_LIMIT)}`,
    cpu: `${n(stats.cpu_p50_ms)} ms / ${n(stats.cpu_p99_ms)} ms`,
  };
}
