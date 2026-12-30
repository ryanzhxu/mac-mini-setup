import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { makeSession } from "../src/auth.mjs";
import worker from "../src/worker.mjs";

const PAGE = "https://mini.ryanxu.dev";
const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

const env = (over = {}) => ({
  MINI_API_ORIGIN: "https://mini-api.example",
  DASHBOARD_PASSWORD: "open sesame",
  SESSION_SECRET: "k",
  ACCESS_CLIENT_ID: "the-client-id",
  ACCESS_CLIENT_SECRET: "the-client-secret",
  LOGIN_LIMIT: { limit: async () => ({ success: true }) },
  ...over,
});

// Records every call to the mini and answers with `reply`.
function mini(reply = () => Response.json([])) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return reply();
  };
  return calls;
}

async function send(method, path, { session = true, origin = PAGE, body, e = env() } = {}) {
  const headers = {};
  if (session) headers.Cookie = `session=${await makeSession("k", Date.now())}`;
  if (origin) headers.Origin = origin;
  return worker.fetch(new Request(PAGE + path, { method, headers, body }), e);
}

const login = (password, opts = {}) =>
  send("POST", "/api/login", { session: false, body: JSON.stringify({ password }), ...opts });

test("every /api route but login is 401 without a session, and the mini is not called", async () => {
  const calls = mini();
  for (const [method, path] of [
    ["GET", "/api/jobs"], ["GET", "/api/jobs/hktd-check"], ["GET", "/api/jobs/hktd-check/log"],
    ["POST", "/api/jobs/hktd-check/run"], ["POST", "/api/jobs/hktd-check/disable"], ["POST", "/api/logout"], ["GET", "/api/cloudflare"], ["GET", "/api/ci"],
  ]) {
    assert.equal((await send(method, path, { session: false })).status, 401, `${method} ${path}`);
  }
  assert.equal(calls.length, 0);
});

test("the right password sets a locked-down session cookie", async () => {
  const response = await login("open sesame");
  assert.equal(response.status, 204);
  const cookie = response.headers.get("Set-Cookie");
  for (const part of ["session=", "HttpOnly", "Secure", "SameSite=Strict", "Path=/", "Max-Age=2592000"]) {
    assert.ok(cookie.includes(part), part);
  }
});

test("wrong or unreadable password is 401 with no cookie", async () => {
  for (const response of [await login("nope"), await send("POST", "/api/login", { session: false, body: "not json" })]) {
    assert.equal(response.status, 401);
    assert.equal(response.headers.get("Set-Cookie"), null);
  }
});

test("a throttled login is 429 even with the right password, keyed on the caller's address", async () => {
  const keys = [];
  const e = env({ LOGIN_LIMIT: { limit: async ({ key }) => { keys.push(key); return { success: false }; } } });
  const request = new Request(PAGE + "/api/login", {
    method: "POST", headers: { Origin: PAGE, "CF-Connecting-IP": "203.0.113.7" },
    body: JSON.stringify({ password: "open sesame" }),
  });
  assert.equal((await worker.fetch(request, e)).status, 429);
  assert.deepEqual(keys, ["203.0.113.7"]);
});

test("a POST whose Origin is missing or not the page is 403, and the mini is not called", async () => {
  const calls = mini();
  for (const origin of ["https://evil.example", null]) {
    assert.equal((await send("POST", "/api/jobs/hktd-check/run", { origin })).status, 403);
    assert.equal((await login("open sesame", { origin })).status, 403);
  }
  assert.equal(calls.length, 0);
});

test("the service token goes to the mini and never comes back", async () => {
  const calls = mini(() => Response.json({ started: true }, { headers: { "CF-Access-Client-Secret": "the-client-secret" } }));
  const response = await send("POST", "/api/jobs/hktd-check/run");
  assert.equal(calls[0].url, "https://mini-api.example/jobs/hktd-check/run");
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.redirect, "manual");
  assert.equal(calls[0].init.headers["CF-Access-Client-Id"], "the-client-id");
  assert.equal(calls[0].init.headers["CF-Access-Client-Secret"], "the-client-secret");
  const seen = [...response.headers].join() + (await response.text());
  assert.ok(!seen.includes("the-client-secret"));
});

test("only a numeric lines parameter is forwarded to the log route", async () => {
  const calls = mini(() => Response.json({ lines: [] }));
  await send("GET", "/api/jobs/hktd-check/log?lines=2000&x=1");
  await send("GET", "/api/jobs/hktd-check/log?lines=../../etc");
  assert.deepEqual(calls.map((c) => c.url), [
    "https://mini-api.example/jobs/hktd-check/log?lines=2000",
    "https://mini-api.example/jobs/hktd-check/log",
  ]);
});

const html = (status) => () => new Response("<html>", { status, headers: { "Content-Type": "text/html" } });
const thrown = (name) => () => { throw new DOMException("x", name); };

for (const [what, reply, reason] of [
  ["an Access login redirect", html(302), "access_denied"],
  ["an Access 401", html(401), "access_denied"],
  ["a tunnel 502 page", html(502), "bad_response"],
  ["a 200 HTML page", html(200), "bad_response"],
  ["broken JSON", () => new Response("{", { headers: { "Content-Type": "application/json" } }), "bad_response"],
  ["a network error", thrown("NetworkError"), "network"],
  ["a timeout", thrown("TimeoutError"), "timeout"],
]) {
  test(`${what} is mini_unreachable/${reason}`, async () => {
    mini(reply);
    const response = await send("GET", "/api/jobs");
    assert.equal(response.status, 502);
    assert.deepEqual(await response.json(), { error: "mini_unreachable", reason });
  });
}

test("a JSON error from the mini passes through with its status, uncached", async () => {
  mini(() => Response.json({ error: "job is disabled" }, { status: 409 }));
  const response = await send("POST", "/api/jobs/hktd-check/run");
  assert.equal(response.status, 409);
  assert.deepEqual(await response.json(), { error: "job is disabled" });
  assert.equal(response.headers.get("Cache-Control"), "no-store");
});

test("odd paths and wrong methods are 404 and not forwarded", async () => {
  const calls = mini();
  for (const [method, path] of [
    ["GET", "/api/jobs/..%2Fx"], ["GET", "/api/jobs/a/b"], ["GET", "/api/nope"],
    ["GET", "/api/jobs/hktd-check/run"], ["POST", "/api/jobs"], ["POST", "/api/jobs/hktd-check/log"],
    ["GET", "/elsewhere"],
  ]) {
    assert.equal((await send(method, path)).status, 404, `${method} ${path}`);
  }
  assert.equal(calls.length, 0);
});

test("logout clears the cookie", async () => {
  const response = await send("POST", "/api/logout");
  assert.equal(response.status, 204);
  assert.ok(response.headers.get("Set-Cookie").includes("Max-Age=0"));
});

test("guesses from one IPv6 /64 share a throttle; other networks do not", async () => {
  const keys = [];
  const e = env({ LOGIN_LIMIT: { limit: async ({ key }) => { keys.push(key); return { success: false }; } } });
  for (const ip of [
    "2001:db8:1:2::1", "2001:0db8:0001:0002:ffff:ffff:ffff:ffff", "2001:db8:1:3::1", "2001:db8::5", "203.0.113.7",
  ]) {
    await worker.fetch(new Request(PAGE + "/api/login", {
      method: "POST", headers: { Origin: PAGE, "CF-Connecting-IP": ip }, body: "{}",
    }), e);
  }
  assert.deepEqual(keys, ["2001:db8:1:2", "2001:db8:1:2", "2001:db8:1:3", "2001:db8:0:0", "203.0.113.7"]);
});

test("usage figures are served to a signed-in user, without the token", async () => {
  mini(() => Response.json({ data: { viewer: { accounts: [{ worker: [], kv: [{ sum: { requests: 3 } }] }] } } }));
  const response = await send("GET", "/api/cloudflare", { e: env({ CF_ANALYTICS_TOKEN: "analytics-token" }) });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  const text = await response.text();
  assert.equal(JSON.parse(text).kv_writes, 3);
  assert.ok(!text.includes("analytics-token"));
});

test("unreadable analytics is a 502, and posting to it is a 404", async () => {
  mini(() => new Response("nope", { status: 500 }));
  const e = env({ CF_ANALYTICS_TOKEN: "analytics-token" });
  const response = await send("GET", "/api/cloudflare", { e });
  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { error: "analytics_unavailable" });
  assert.equal((await send("POST", "/api/cloudflare", { e })).status, 404);
});

test("the CI list is read from the mini", async () => {
  const calls = mini(() => Response.json({ checked_at: null, red: {} }));
  assert.equal((await send("GET", "/api/ci")).status, 200);
  assert.equal(calls[0].url, "https://mini-api.example/ci");
});
