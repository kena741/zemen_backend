import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { relay } from "./relay.js";

const KEY = "CHASECK_TEST-unit";
const ALLOWED = `abc, ${createHash("sha256").update(KEY).digest("hex")}`;
const call = (method, path, { key = KEY, body } = {}) =>
  relay(new Request("https://relay.test" + path, {
    method, body, headers: key ? { authorization: `Bearer ${key}` } : {},
  }), ALLOWED);

test("forwards an allowed call unchanged", async (t) => {
  const fetched = t.mock.method(globalThis, "fetch", async () => Response.json({ ok: 1 }, { status: 400 }));
  const res = await call("POST", "/v1/transaction/initialize", { body: '{"amount":"10"}' });
  assert.equal(res.status, 400);
  assert.deepEqual(await res.json(), { ok: 1 });
  const [url, init] = fetched.mock.calls[0].arguments;
  assert.equal(url, "https://api.chapa.co/v1/transaction/initialize");
  assert.equal(init.body, '{"amount":"10"}');
  assert.equal(init.headers.authorization, `Bearer ${KEY}`);
});

test("refuses unknown keys, payouts and other paths without calling Chapa", async (t) => {
  const fetched = t.mock.method(globalThis, "fetch", async () => Response.json({}));
  assert.equal((await call("GET", "/v1/banks", { key: "other" })).status, 401);
  assert.equal((await call("GET", "/v1/banks", { key: "" })).status, 401);
  assert.equal((await call("POST", "/v1/transfers")).status, 404);
  assert.equal((await call("GET", "/v1/transaction/verify/a/b")).status, 404);
  assert.equal((await call("DELETE", "/v1/banks")).status, 404);
  assert.equal(fetched.mock.callCount(), 0);
});

test("reports a Chapa outage as 502", async (t) => {
  t.mock.method(globalThis, "fetch", async () => { throw new Error("down"); });
  assert.equal((await call("GET", "/v1/banks")).status, 502);
});
