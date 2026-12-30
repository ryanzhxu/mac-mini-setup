// Routing for /api/*. Everything else is a static file in public/, which
// Cloudflare serves without running this.

import { workerStats } from "./analytics.mjs";
import { isValidSession, makeSession, passwordMatches, SESSION_MS } from "./auth.mjs";
import { callMini, json } from "./mini.mjs";

const JOB_ROUTE = /^\/api\/jobs(?:\/([a-z0-9-]+)(?:\/(log|enable|disable|run))?)?$/;
const CHANGES = ["enable", "disable", "run"];

const noContent = (cookie) =>
  new Response(null, { status: 204, headers: { "Set-Cookie": cookie, "Cache-Control": "no-store" } });

const sessionCookie = (value, maxAge) =>
  `session=${value}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=${maxAge}`;

function readSession(request) {
  return /(?:^|;\s*)session=([^;]*)/.exec(request.headers.get("Cookie") ?? "")?.[1];
}

// Who to throttle. One IPv6 subscriber holds a whole /64, so the full address
// would give a guesser a fresh allowance for every attempt.
function throttleKey(address) {
  if (!address.includes(":")) return address;
  const [head, tail] = address.split("::");
  const groups = head ? head.split(":") : [];
  if (tail !== undefined) {
    const rest = tail ? tail.split(":") : [];
    groups.push(...Array(Math.max(0, 8 - groups.length - rest.length)).fill("0"), ...rest);
  }
  return groups.slice(0, 4).map((g) => parseInt(g, 16).toString(16)).join(":");
}

async function login(request, env) {
  // Throttle before looking at the password, so guessing stays slow.
  const key = throttleKey(request.headers.get("CF-Connecting-IP") ?? "unknown");
  if (!(await env.LOGIN_LIMIT.limit({ key })).success) return json({ error: "too many attempts" }, 429);
  const body = await request.json().catch(() => null);
  if (!(await passwordMatches(body?.password, env.DASHBOARD_PASSWORD))) {
    return json({ error: "wrong password" }, 401);
  }
  const session = await makeSession(env.SESSION_SECRET, Date.now());
  return noContent(sessionCookie(session, SESSION_MS / 1000));
}

async function usage(env) {
  try {
    return json(await workerStats(env, Date.now()));
  } catch (error) {
    console.warn("analytics unavailable:", error.message);
    return json({ error: "analytics_unavailable" }, 502);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const { pathname } = url;
    if (!pathname.startsWith("/api/")) return json({ error: "not found" }, 404);

    // Another website can make a browser POST here; it cannot forge Origin.
    if (request.method === "POST" && request.headers.get("Origin") !== url.origin) {
      return json({ error: "forbidden" }, 403);
    }
    if (pathname === "/api/login" && request.method === "POST") return login(request, env);
    if (!(await isValidSession(readSession(request), env.SESSION_SECRET, Date.now()))) {
      return json({ error: "not signed in" }, 401);
    }
    if (pathname === "/api/logout" && request.method === "POST") return noContent(sessionCookie("", 0));

    if (pathname === "/api/cloudflare" && request.method === "GET") return usage(env);

    if (pathname === "/api/ci" && request.method === "GET") return callMini(env, "GET", "/ci");

    const match = JOB_ROUTE.exec(pathname);
    const [, id, action] = match ?? [];
    if (!match || request.method !== (CHANGES.includes(action) ? "POST" : "GET")) {
      return json({ error: "not found" }, 404);
    }
    let path = pathname.slice("/api".length);
    const lines = url.searchParams.get("lines");
    if (action === "log" && /^\d+$/.test(lines ?? "")) path += `?lines=${lines}`;
    return callMini(env, request.method, path);
  },
};
