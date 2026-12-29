// The bubble-waffle-ordering Worker's figures, from Cloudflare's analytics.
// Anything that stops us looking throws: it must never read as "no traffic".

const ENDPOINT = "https://api.cloudflare.com/client/v4/graphql";
const ACCOUNT = "d44dbde9f9651ba103e8df4204017aec";
const SCRIPT = "bubble-waffle-ordering";
const NAMESPACES = ["186645d465a14d17b40f555b1b317b35", "2559db57ec094184b6e597e35c5cfeb5"];
const TIMEOUT_MS = 10000;

const QUERY = `query($account: String!, $script: String!, $namespaces: [String!], $dayAgo: Time!, $midnight: Time!, $now: Time!) {
  viewer { accounts(filter: { accountTag: $account }) {
    worker: workersInvocationsAdaptive(limit: 1, filter: { scriptName: $script, datetime_geq: $dayAgo, datetime_leq: $now }) {
      sum { requests errors } quantiles { cpuTimeP50 cpuTimeP99 }
    }
    kv: kvOperationsAdaptiveGroups(limit: 1, filter: { namespaceId_in: $namespaces, actionType: "write", datetime_geq: $midnight, datetime_leq: $now }) {
      sum { requests }
    }
  } }
}`;

const stamp = (ms) => new Date(ms).toISOString().replace(/\.\d+Z$/, "Z");
const milliseconds = (microseconds) => Math.round(microseconds / 100) / 10;

export async function workerStats(env, nowMs, fetchImpl = fetch) {
  if (!env.CF_ANALYTICS_TOKEN) throw new Error("CF_ANALYTICS_TOKEN is not set");
  const variables = {
    account: ACCOUNT,
    script: SCRIPT,
    namespaces: NAMESPACES,
    dayAgo: stamp(nowMs - 24 * 60 * 60 * 1000),
    midnight: stamp(nowMs - (nowMs % (24 * 60 * 60 * 1000))), // the KV allowance resets at 00:00 UTC
    now: stamp(nowMs),
  };
  const response = await fetchImpl(ENDPOINT, {
    method: "POST",
    signal: AbortSignal.timeout(TIMEOUT_MS),
    headers: { Authorization: `Bearer ${env.CF_ANALYTICS_TOKEN}`, "Content-Type": "application/json" },
    body: JSON.stringify({ query: QUERY, variables }),
  });
  if (!response.ok) throw new Error(`analytics answered ${response.status}`);
  const { data, errors } = await response.json();
  if (errors?.length) throw new Error(errors[0].message);
  const account = data?.viewer?.accounts?.[0];
  if (!account) throw new Error("the token cannot see the account");

  const [worker] = account.worker;
  return {
    requests: worker?.sum.requests ?? 0,
    errors: worker?.sum.errors ?? 0,
    kv_writes: account.kv[0]?.sum.requests ?? 0,
    cpu_p50_ms: milliseconds(worker?.quantiles.cpuTimeP50 ?? 0),
    cpu_p99_ms: milliseconds(worker?.quantiles.cpuTimeP99 ?? 0),
  };
}
