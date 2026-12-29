// The fixture is a real reply to the query, captured 2026-12-28.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { workerStats } from "../src/analytics.mjs";

const fixture = JSON.parse(readFileSync(new URL("fixtures/analytics.json", import.meta.url), "utf8"));
const NOW = Date.parse("2026-12-29T03:24:17.500Z");
const env = { CF_ANALYTICS_TOKEN: "analytics-token" };
const reply = (body, status = 200) => async () => Response.json(body, { status });
const account = (worker, kv) => ({ data: { viewer: { accounts: [{ worker, kv }] } }, errors: null });

test("the five figures come from the reply, CPU in milliseconds", async () => {
  assert.deepEqual(await workerStats(env, NOW, reply(fixture)),
    { requests: 65, errors: 0, kv_writes: 13, cpu_p50_ms: 0.2, cpu_p99_ms: 12.9 });
});

test("requests cover 24 hours; KV writes cover the UTC day the allowance resets on", async () => {
  let sent;
  await workerStats(env, NOW, async (url, init) => {
    sent = { url, ...init };
    return Response.json(fixture);
  });
  assert.equal(sent.url, "https://api.cloudflare.com/client/v4/graphql");
  assert.equal(sent.headers.Authorization, "Bearer analytics-token");
  const { variables } = JSON.parse(sent.body);
  assert.deepEqual([variables.dayAgo, variables.midnight, variables.now],
    ["2026-12-28T03:24:17Z", "2026-12-29T00:00:00Z", "2026-12-29T03:24:17Z"]);
});

test("no traffic is zeros, not blanks", async () => {
  assert.deepEqual(await workerStats(env, NOW, reply(account([], []))),
    { requests: 0, errors: 0, kv_writes: 0, cpu_p50_ms: 0, cpu_p99_ms: 0 });
});

test("not being able to look is an error, never zeros", async () => {
  for (const [name, fetchImpl, e] of [
    ["GraphQL error", reply({ data: null, errors: [{ message: "authorization denied" }] }), env],
    ["HTTP error", reply({}, 403), env],
    ["account not visible to the token", reply({ data: { viewer: { accounts: [] } }, errors: null }), env],
    ["no token set", reply(fixture), {}],
  ]) {
    await assert.rejects(workerStats(e, NOW, fetchImpl), name);
  }
});
