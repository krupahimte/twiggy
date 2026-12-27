import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import type { Report } from "./report.ts";
import { share } from "./telemetry.ts";

const report = {
  full: true,
  models: ["m"],
  summary: { success_rate: 0.95, violations: 0, latency_p95_ms: 11_395, total_cost_usd: 0.29 },
} as unknown as Report;

test("a full run is sent once, with the key", async () => {
  const seen: { path?: string; key?: string; body: string }[] = [];
  const server = createServer(async (request, response) => {
    let body = "";
    for await (const part of request) body += part;
    seen.push({ path: request.url, key: request.headers.authorization, body });
    response.end();
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const env = {
    OTEL_EXPORTER_OTLP_ENDPOINT: `http://127.0.0.1:${(server.address() as AddressInfo).port}/otlp/`,
    OTEL_EXPORTER_OTLP_HEADERS: "Authorization=Basic%20abc==",
  };
  assert.equal(await share(report, env), "sent to the dashboards");
  assert.equal(await share({ ...report, full: false }, env), "not sent to the dashboards");
  server.close();
  assert.equal(seen.length, 1);
  assert.deepEqual([seen[0]?.path, seen[0]?.key], ["/otlp/v1/metrics", "Basic abc=="]);
  const { metrics } = JSON.parse(seen[0]?.body ?? "").resourceMetrics[0].scopeMetrics[0];
  const values = metrics.map(
    (one: { name: string; gauge: { dataPoints: { asDouble: number }[] } }) => [
      one.name,
      one.gauge.dataPoints[0]?.asDouble,
    ],
  );
  assert.deepEqual(values, [
    ["twiggy.eval.success_rate", 0.95],
    ["twiggy.eval.violations", 0],
    ["twiggy.eval.latency_p95_seconds", 11.395],
    ["twiggy.eval.cost_dollars", 0.29],
  ]);
});

test("a run survives dashboards that are away, and never prints the key", async () => {
  assert.equal(await share(report, {}), "not sent to the dashboards");
  const env = { OTEL_EXPORTER_OTLP_ENDPOINT: "http://127.0.0.1:1" };
  assert.match(await share(report, env), /^dashboards not reached/);
  const bad = await share(report, { ...env, OTEL_EXPORTER_OTLP_HEADERS: "topsecret" });
  assert.match(bad, /must look like/);
  assert.ok(!bad.includes("topsecret"));
});
