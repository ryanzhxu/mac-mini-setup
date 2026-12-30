// The page. All data reaches the screen through textContent -- never as HTML.
import { ciView, toView, usageView } from "./view.mjs";

const REFRESH_MS = 30000;
const $ = (id) => document.getElementById(id);

let view = null;   // last good job list; null whenever the mini is out of reach
let usage = null;
let ci = null;
let openId = null;
let log = { id: null, lines: null, requested: 200 };
const busy = new Set(); // job ids with a change in flight
let generation = 0; // bumped by each refresh and sign-out; older replies are dropped

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

class Unreachable extends Error {}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Unreachable("no connection");
  }
  if (response.status === 401 && path !== "/api/login") {
    showLogin();
    throw new Error("signed out");
  }
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (body?.error === "mini_unreachable") throw new Unreachable(body.reason);
  if (!response.ok) {
    const error = new Error(body?.error ?? `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return body;
}

function showLogin() {
  generation++;
  view = null;
  closePanel();
  $("app").hidden = true;
  $("login").hidden = false;
  $("password").focus();
}

// The banner replaces the rows: nothing stale may sit there looking live.
function showUnreachable(reason) {
  view = null;
  closePanel();
  $("dashboard").hidden = true;
  $("rows").replaceChildren();
  $("subtitle").textContent = "";
  $("banner").textContent = `Can't reach the mini (${reason}). Job status is unknown.`;
  $("banner").hidden = false;
}

let toastTimer;
function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4000);
}

async function refresh() {
  const mine = ++generation;
  let jobs;
  try {
    jobs = await api("/api/jobs");
    if (!Array.isArray(jobs)) throw new Unreachable("bad_response");
  } catch (error) {
    if (mine !== generation) return;
    showUnreachable(error.message);
    $("app").hidden = !$("login").hidden;
    return;
  }
  if (mine !== generation) return;
  view = toView(jobs, Date.now());
  $("login").hidden = true;
  $("app").hidden = false;
  $("banner").hidden = true;
  $("dashboard").hidden = false;
  render();
}

async function refreshUsage() {
  try {
    usage = await api("/api/cloudflare");
  } catch {
    usage = null; // only this panel goes blank
  }
  if (view) render();
}

async function refreshCi() {
  try {
    ci = await api("/api/ci");
  } catch {
    ci = null; // reads as "unknown", never as green
  }
  if (view) render();
}

function ciRow(item) {
  const link = el("a", { text: `${item.repo} · ${item.workflow}`, target: "_blank", rel: "noreferrer" });
  if (item.url?.startsWith("https://github.com/")) link.setAttribute("href", item.url);
  return el("li", {}, link,
    el("span", { class: "pill pill-WARN", text: item.stage }),
    el("span", { text: item.impact }),
    el("span", { class: "num", text: item.since }));
}

async function change(id, action) {
  if (busy.has(id)) return;
  busy.add(id);
  render();
  try {
    await api(`/api/jobs/${id}/${action}`, { method: "POST" });
    toast(action === "run" ? `${id}: started` : `${id}: ${action}d`);
  } catch (error) {
    if (error instanceof Unreachable) showUnreachable(error.message);
    else if (error.message !== "signed out") toast(`${id}: ${error.message}`);
  } finally {
    busy.delete(id);
  }
  if ($("login").hidden) await refresh();
}

function toggle(row) {
  return el("button", {
    class: "toggle", role: "switch", "aria-checked": String(row.enabled), "aria-label": `${row.id} enabled`,
    ...(busy.has(row.id) ? { disabled: "" } : {}),
    onclick: (event) => { event.stopPropagation(); change(row.id, row.enabled ? "disable" : "enable"); },
  });
}

function runButton(row) {
  return el("button", {
    class: "run", text: "RUN NOW", ...(busy.has(row.id) ? { disabled: "" } : {}),
    onclick: (event) => { event.stopPropagation(); change(row.id, "run"); },
  });
}

const pill = (row) => el("span", { class: `pill pill-${row.statusLabel.replace(" ", "-")}`, text: row.statusLabel });

const figure = (label, value, cls) =>
  el("div", cls ? { class: cls } : {}, el("p", { class: "label", text: label }), el("p", { class: "value", text: value }));

function render() {
  const figures = usageView(usage);
  const builds = ciView(ci, Date.now());
  $("ci-note").textContent = builds.note;
  $("ci").replaceChildren(...builds.rows.map(ciRow));
  $("subtitle").textContent = `${view.tiles.jobs} jobs across ${view.tiles.projects} projects`;
  $("tiles").replaceChildren(
    figure("JOBS", String(view.tiles.jobs), "tile"),
    figure("RUNNING NOW", String(view.tiles.running), "tile"),
    figure("CF REQUESTS / 24H", figures.requests, "tile"),
    figure("CF ERRORS / 24H", figures.errors, "tile"),
  );
  $("usage").replaceChildren(
    figure("REQUESTS 24H", figures.requests),
    figure("ERRORS 24H", figures.errors),
    figure("KV WRITES", figures.kvWrites),
    figure("CPU p50/p99", figures.cpu),
  );

  const rows = [];
  for (const group of view.groups) {
    const heading = el("td", { colspan: "8", text: group.project });
    heading.style.borderLeftColor = group.color;
    rows.push(el("tr", { class: "group" }, heading));
    for (const row of group.rows) {
      const open = () => openPanel(row.id);
      rows.push(el("tr", { class: row.id === openId ? "job open" : "job", onclick: open },
        // a real button so the panel is reachable from the keyboard
        el("td", {}, el("button", { class: "name", text: row.id })),
        el("td", { text: row.schedule }),
        el("td", {}, pill(row)),
        el("td", { class: "num", text: row.lastRun }),
        el("td", { class: "num", text: row.duration }),
        el("td", { class: "num", text: row.memory }),
        el("td", {}, toggle(row)),
        el("td", {}, runButton(row)),
      ));
    }
  }
  $("rows").replaceChildren(...rows);
  renderPanel();
}

function renderPanel() {
  const group = view?.groups.find((g) => g.rows.some((r) => r.id === openId));
  const row = group?.rows.find((r) => r.id === openId);
  if (!row) return;
  const swatch = el("i");
  swatch.style.background = group.color;
  const output = el("pre");
  if (log.id !== row.id || log.lines === null) output.textContent = "loading…";
  else if (log.lines === false) output.textContent = "could not read the log";
  else if (!log.lines.length) output.textContent = "no log output yet";
  else {
    const clipped = log.lines.length >= log.requested ? "⋯ earlier lines not shown\n" : "";
    output.textContent = clipped + log.lines.join("\n");
  }
  const previous = $("panel").querySelector("pre");
  const stick = !previous || previous.scrollTop + previous.clientHeight >= previous.scrollHeight - 4;
  const offset = previous?.scrollTop ?? 0;

  $("panel").replaceChildren(
    el("button", { class: "close", text: "✕", "aria-label": "Close", onclick: closePanel }),
    el("section", {},
      el("h2", { text: row.id }),
      el("p", { class: "project" }, swatch, group.project),
      el("p", { class: "state" }, pill(row), row.schedule),
      el("div", { class: "stats" }, figure("LAST RUN", row.lastRun), figure("DURATION", row.duration), figure("MEM", row.memory)),
      el("p", { class: "note", text: row.note })),
    el("section", {},
      el("div", { class: "enabled" }, "Enabled", toggle(row)),
      runButton(row)),
    el("section", { class: "log" },
      el("header", {},
        el("span", { class: "label", text: `LOG · LAST ${log.requested} LINES` }),
        el("button", { class: "link", text: "View full log", onclick: () => loadLog(row.id, 2000) })),
      output),
  );
  $("panel").hidden = $("scrim").hidden = false;
  output.scrollTop = stick ? output.scrollHeight : offset; // newest at the bottom
}

async function loadLog(id, requested) {
  if (log.id !== id || log.requested !== requested) log = { id, lines: null, requested };
  renderPanel();
  let lines;
  try {
    lines = (await api(`/api/jobs/${id}/log?lines=${requested}`)).lines;
  } catch (error) {
    if (error instanceof Unreachable) return showUnreachable(error.message);
    lines = false;
  }
  if (openId !== id || log.requested !== requested) return; // the panel moved on
  log = { id, lines, requested };
  renderPanel();
}

function openPanel(id) {
  openId = id;
  log = { id, lines: null, requested: 200 };
  render();
  loadLog(id, 200);
}

function closePanel() {
  openId = null;
  $("panel").hidden = $("scrim").hidden = true;
  $("panel").replaceChildren();
  if (view) render();
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  try {
    await api("/api/login", { method: "POST", body: JSON.stringify({ password: $("password").value }) });
  } catch (error) {
    $("login-error").textContent = error.status === 429 ? "Too many attempts. Wait a minute." : error.message;
    return;
  }
  $("password").value = "";
  $("login").hidden = true;
  await refresh();
  refreshUsage();
  refreshCi();
});
$("logout").addEventListener("click", async () => {
  try {
    await api("/api/logout", { method: "POST" });
  } catch (error) {
    // the cookie is still there, so showing the sign-in form would be a lie
    if (error.message !== "signed out") toast("Sign out failed. You are still signed in.");
    return;
  }
  showLogin();
});
$("scrim").addEventListener("click", closePanel);
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && openId) closePanel(); });

async function tick() {
  if (document.visibilityState !== "visible" || !$("login").hidden) return;
  await Promise.all([refresh(), refreshUsage(), refreshCi()]);
  if (openId) loadLog(openId, log.requested);
}
setInterval(tick, REFRESH_MS);
document.addEventListener("visibilitychange", tick);

await refresh();
if ($("login").hidden) {
  refreshUsage();
  refreshCi();
}
