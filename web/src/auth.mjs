// The one shared password and the signed session cookie that follows it.
// No server-side session store: the cookie is "<expiry ms>.<HMAC of expiry>".

export const SESSION_MS = 30 * 24 * 60 * 60 * 1000;

const bytes = (text) => new TextEncoder().encode(text);

async function sign(secret, message) {
  const key = await crypto.subtle.importKey(
    "raw", bytes(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, bytes(message));
  return [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Compares every byte, so the time taken says nothing about where they differ.
async function sameText(a, b) {
  const [x, y] = await Promise.all(
    [a, b].map(async (t) => new Uint8Array(await crypto.subtle.digest("SHA-256", bytes(t)))));
  let difference = 0;
  for (let i = 0; i < x.length; i++) difference |= x[i] ^ y[i];
  return difference === 0;
}

export async function passwordMatches(given, expected) {
  if (!expected || typeof given !== "string") return false;
  return sameText(given, expected);
}

export async function makeSession(secret, nowMs) {
  if (!secret) throw new Error("SESSION_SECRET is not set");
  const expires = String(nowMs + SESSION_MS);
  return `${expires}.${await sign(secret, expires)}`;
}

export async function isValidSession(value, secret, nowMs) {
  if (!secret || typeof value !== "string") return false;
  const [expires, mac, ...rest] = value.split(".");
  if (!mac || rest.length || !(Number(expires) > nowMs)) return false;
  return sameText(mac, await sign(secret, expires));
}
