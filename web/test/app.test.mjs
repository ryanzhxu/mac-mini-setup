// app.mjs against a stand-in DOM: sign-out and overlapping refreshes.
import { test } from "node:test";
import assert from "node:assert/strict";

const element = () => ({
  hidden: false, textContent: "", value: "", style: {}, children: [], handlers: {}, scrollTop: 0,
  addEventListener(type, handler) { this.handlers[type] = handler; },
  setAttribute() {}, focus() {}, querySelector: () => null,
  append(...nodes) { this.children.push(...nodes); },
  replaceChildren(...nodes) { this.children = nodes; },
});
const byId = new Map();
const $ = (id) => byId.get(id) ?? byId.set(id, element()).get(id);
for (const id of ["login", "app", "dashboard", "banner", "panel", "scrim", "toast"]) $(id).hidden = true;

globalThis.document = { getElementById: $, createElement: element, addEventListener() {}, visibilityState: "visible" };
let tick;
globalThis.setInterval = (handler) => { tick = handler; return 0; };

const jobs = (count) => Response.json(Array.from({ length: count }, (_, i) =>
  ({ job_id: `job-${i}`, project: "p", status: "ok", enabled: true, running: false })));
const held = () => { let release; const promise = new Promise((r) => { release = r; }); return { promise, release }; };

let onJobs = () => jobs(1);
let onLogout = () => new Response(null, { status: 204 });
globalThis.fetch = async (path) => {
  if (path === "/api/jobs") return onJobs();
  if (path === "/api/logout") return onLogout();
  return Response.json({ error: "not found" }, { status: 404 });
};

await import("../public/app.mjs");
const clickSignOut = () => $("logout").handlers.click();

test("an older refresh reply does not overwrite a newer one", async () => {
  const slow = held();
  onJobs = () => slow.promise;
  const first = tick();
  onJobs = () => jobs(3);
  await tick();
  slow.release(jobs(2));
  await first;
  assert.equal($("subtitle").textContent, "3 jobs across 1 projects");
});

test("a sign out that fails leaves you signed in and says so", async () => {
  onJobs = () => jobs(1);
  onLogout = () => Response.json({ error: "boom" }, { status: 500 });
  await clickSignOut();
  assert.deepEqual([$("login").hidden, $("app").hidden], [true, false]);
  assert.match($("toast").textContent, /Sign out failed/);
});

test("a refresh that lands after sign out does not bring the dashboard back", async () => {
  $("login").hidden = true;   // signed in, whatever the test above left behind
  $("app").hidden = false;
  onLogout = () => new Response(null, { status: 204 });
  const slow = held();
  onJobs = () => slow.promise;
  const inFlight = tick();
  await clickSignOut();
  slow.release(jobs(1));
  await inFlight;
  assert.deepEqual([$("login").hidden, $("app").hidden], [false, true]);
});
