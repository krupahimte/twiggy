import assert from "node:assert/strict";
import { test } from "node:test";
import { proxyHeaders } from "./proxy.ts";

test("a visitor cannot pass for the proxy", () => {
  const sent = new Headers({ "X-Proxy-Secret": "guess", "X-Real-IP": "192.0.2.1" });
  assert.equal(proxyHeaders(sent, undefined).get("x-proxy-secret"), null);
  assert.equal(proxyHeaders(sent, "ours").get("x-proxy-secret"), "ours");
});

test("what the API checks passes through unchanged", () => {
  const sent = { cookie: "a=1; b=2", origin: "http://localhost:3000", "x-csrf-token": "t" };
  assert.deepEqual(Object.fromEntries(proxyHeaders(new Headers(sent), undefined)), sent);
});
