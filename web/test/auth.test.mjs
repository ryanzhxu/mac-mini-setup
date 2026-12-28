import { test } from "node:test";
import assert from "node:assert/strict";
import { isValidSession, makeSession, passwordMatches } from "../src/auth.mjs";

test("a fresh session is valid", async () => {
  assert.equal(await isValidSession(await makeSession("k", 0), "k", 1000), true);
});

test("expired, tampered, wrong-key and missing sessions are rejected", async () => {
  const s = await makeSession("k", 0);
  assert.equal(await isValidSession(s, "k", 31 * 864e5), false);
  assert.equal(await isValidSession(s.replace(/^\d+/, "9999999999999"), "k", 0), false);
  assert.equal(await isValidSession(s, "other", 0), false);
  assert.equal(await isValidSession(undefined, "k", 0), false);
  assert.equal(await isValidSession("garbage", "k", 0), false);
});

test("an unset session secret validates nothing", async () => {
  assert.equal(await isValidSession("1.x", undefined, 0), false);
  await assert.rejects(makeSession(undefined, 0));
});

test("password must match exactly; unset password matches nothing", async () => {
  assert.equal(await passwordMatches("pw", "pw"), true);
  assert.equal(await passwordMatches("pw ", "pw"), false);
  assert.equal(await passwordMatches("", undefined), false);
  assert.equal(await passwordMatches("", ""), false);
  assert.equal(await passwordMatches(undefined, "pw"), false);
});
