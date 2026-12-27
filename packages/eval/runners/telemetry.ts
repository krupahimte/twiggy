import type { Report } from "./report.ts";

type Env = Record<string, string | undefined>;

/** Splits `name=value,name=value`, where values may be percent-encoded. */
export function headersFrom(raw: string): Record<string, string> {
  const pairs = raw.split(",").filter((pair) => pair.trim());
  return Object.fromEntries(
    pairs.map((pair) => {
      const at = pair.indexOf("=");
      // Without the text, because it holds a key.
      if (at < 1)
        throw new Error("OTEL_EXPORTER_OTLP_HEADERS must look like name=value,name=value");
      return [pair.slice(0, at).trim(), decodeURIComponent(pair.slice(at + 1)).trim()];
    }),
  );
}

/** The numbers of a run as OTLP, the format of the API's own metrics. */
export function asMetrics({ summary, models }: Report, now: number) {
  const gauges = {
    success_rate: summary.success_rate,
    violations: summary.violations,
    latency_p95_seconds: summary.latency_p95_ms / 1000,
    cost_dollars: summary.total_cost_usd,
  };
  const attributes = [{ key: "model", value: { stringValue: models.join(",") } }];
  const metrics = Object.entries(gauges).map(([name, asDouble]) => ({
    name: `twiggy.eval.${name}`,
    gauge: { dataPoints: [{ asDouble, timeUnixNano: `${now}000000`, attributes }] },
  }));
  const resource = {
    attributes: [{ key: "service.name", value: { stringValue: "twiggy-eval" } }],
  };
  return { resourceMetrics: [{ resource, scopeMetrics: [{ scope: { name: "eval" }, metrics }] }] };
}

/** Sends a full run to the dashboards. Without an address, or if that fails, the run still counts. */
export async function share(report: Report, env: Env = process.env): Promise<string> {
  const endpoint = env.OTEL_EXPORTER_OTLP_ENDPOINT;
  if (!endpoint || !report.full) return "not sent to the dashboards";
  try {
    const answer = await fetch(`${endpoint.replace(/\/$/, "")}/v1/metrics`, {
      method: "POST",
      headers: {
        ...headersFrom(env.OTEL_EXPORTER_OTLP_HEADERS ?? ""),
        "Content-Type": "application/json",
      },
      body: JSON.stringify(asMetrics(report, Date.now())),
      signal: AbortSignal.timeout(10_000),
    });
    return answer.ok ? "sent to the dashboards" : `dashboards answered ${answer.status}`;
  } catch (error) {
    return `dashboards not reached: ${error instanceof Error ? error.message : "unknown"}`;
  }
}
