// The only code that talks to the mini. Anything that is not a JSON answer
// from the control API itself is "could not reach the mini", which the page
// must never confuse with "the job is fine".

const TIMEOUT_MS = 10000;
// The control API never answers with these; Cloudflare Access does.
const ACCESS_STATUSES = [301, 302, 303, 401, 403];

export function json(body, status = 200) {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

const unreachable = (reason) => json({ error: "mini_unreachable", reason }, 502);

export async function callMini(env, method, path, fetchImpl = fetch) {
  let status, type, text;
  try {
    const response = await fetchImpl(env.MINI_API_ORIGIN + path, {
      method,
      redirect: "manual",
      signal: AbortSignal.timeout(TIMEOUT_MS),
      headers: {
        "CF-Access-Client-Id": env.ACCESS_CLIENT_ID,
        "CF-Access-Client-Secret": env.ACCESS_CLIENT_SECRET,
      },
    });
    status = response.status;
    type = response.headers.get("Content-Type") ?? "";
    text = await response.text();
  } catch (error) {
    return unreachable(error.name === "TimeoutError" ? "timeout" : "network");
  }
  if (ACCESS_STATUSES.includes(status)) return unreachable("access_denied");
  if (!type.includes("application/json")) return unreachable("bad_response");
  try {
    return json(JSON.parse(text), status);
  } catch {
    return unreachable("bad_response");
  }
}
