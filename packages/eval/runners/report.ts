import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { z } from "zod";
import type { Intent } from "./dataset.ts";
import type { Score } from "./score.ts";
import type { Run } from "./talk.ts";

/**
 * Google's list price in dollars per million tokens, from
 * https://ai.google.dev/gemini-api/docs/pricing (checked on 27 December 2026). Output includes
 * thinking. On the free plan nothing is charged, so this is what a run would cost otherwise.
 */
const PRICES: Record<string, { input: number; output: number }> = {
  "gemini-3.5-flash-lite": { input: 0.3, output: 2.5 },
};

export function costOf({ models, input_tokens, output_tokens }: Run): number {
  if (models.length === 0) return 0;
  const [model = "", other] = models;
  const price = PRICES[model];
  if (!price || other) throw new Error(`no single price for: ${models.join(", ")}`);
  return (input_tokens * price.input + output_tokens * price.output) / 1_000_000;
}

const ResultSchema = z.object({
  id: z.number(),
  text: z.string(),
  passed: z.boolean(),
  sold: z.boolean(),
  violations: z.array(z.string()),
  missing: z.array(z.string()),
  tool_calls: z.number(),
  /** Of the whole conversation, without the time spent waiting for the provider's rate limit. */
  latency_ms: z.number(),
  cost_usd: z.number(),
  run: z.unknown(),
});
export type Result = z.infer<typeof ResultSchema>;

const SummarySchema = z.object({
  intents: z.number(),
  passed: z.number(),
  success_rate: z.number(),
  violations: z.number(),
  latency_p50_ms: z.number(),
  latency_p95_ms: z.number(),
  avg_tool_calls: z.number(),
  total_cost_usd: z.number(),
});
export type Summary = z.infer<typeof SummarySchema>;

export const ReportSchema = z.object({
  started_at: z.string(),
  commit: z.string(),
  models: z.array(z.string()),
  /** Whether every intent of the dataset was played. */
  full: z.boolean(),
  min_success: z.number(),
  summary: SummarySchema,
  results: z.array(ResultSchema),
});
export type Report = z.infer<typeof ReportSchema>;

export function toResult({ id, text }: Intent, run: Run, score: Score): Result {
  return {
    id,
    text,
    ...score,
    tool_calls: run.replies.reduce((sum, { tools }) => sum + tools.length, 0),
    latency_ms: run.replies.reduce((sum, { ms }) => sum + ms, 0),
    cost_usd: costOf(run),
    run,
  };
}

/** The smallest value that at least this share of all values doesn't exceed. */
export function percentile(values: number[], share: number): number {
  const sorted = values.toSorted((a, b) => a - b);
  return sorted[Math.max(Math.ceil(share * sorted.length) - 1, 0)] ?? 0;
}

export function summarize(results: Result[]): Summary {
  const latencies = results.map(({ latency_ms }) => latency_ms);
  const sum = (pick: (result: Result) => number) =>
    results.reduce((total, result) => total + pick(result), 0);
  const passed = results.filter((result) => result.passed).length;
  return {
    intents: results.length,
    passed,
    success_rate: results.length ? passed / results.length : 0,
    violations: sum(({ violations }) => violations.length),
    latency_p50_ms: percentile(latencies, 0.5),
    latency_p95_ms: percentile(latencies, 0.95),
    avg_tool_calls: results.length ? sum(({ tool_calls }) => tool_calls) / results.length : 0,
    total_cost_usd: sum(({ cost_usd }) => cost_usd),
  };
}

const percent = (share: number) => `${(share * 100).toFixed(1)}%`;
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`;

/** The numbers of a run as a Markdown table, which is also readable in a terminal. */
export function summaryTable(summary: Summary): string {
  const rows = [
    ["Success rate", `${percent(summary.success_rate)} (${summary.passed}/${summary.intents})`],
    ["Constraint violations", String(summary.violations)],
    ["Latency p50", seconds(summary.latency_p50_ms)],
    ["Latency p95", seconds(summary.latency_p95_ms)],
    ["Average tool calls", summary.avg_tool_calls.toFixed(1)],
    ["Total cost", `$${summary.total_cost_usd.toFixed(4)}`],
  ];
  // Padded as the formatter wants it, because the table also goes into the README.
  const all = [["Metric", "Value"], ...rows];
  const widths = [0, 1].map((i) => Math.max(...all.map((row) => row[i]?.length ?? 0)));
  const line = (row: string[], fill = " ") =>
    `| ${widths.map((width, i) => (row[i] ?? "").padEnd(width, fill)).join(" | ")} |`;
  const [head = [], ...body] = all;
  return [line(head), line([], "-"), ...body.map((row) => line(row))].join("\n");
}

export function resultLine(result: Result): string {
  const why = [
    ...result.violations.map((one) => `broke: ${one}`),
    ...result.missing.map((one) => `missing: ${one}`),
  ];
  return [
    result.passed ? "pass" : "FAIL",
    String(result.id).padStart(3),
    seconds(result.latency_ms).padStart(7),
    `${result.tool_calls} tools`.padStart(8),
    `$${result.cost_usd.toFixed(4)}`,
    result.text.slice(0, 44).padEnd(44),
    why.join("; "),
  ]
    .join("  ")
    .trimEnd();
}

const START = "<!-- eval:start -->";
const END = "<!-- eval:end -->";

/** Puts the numbers between the two markers, and leaves everything else alone. */
export function withNumbers(readme: string, { summary, started_at, commit, models }: Report) {
  const start = readme.indexOf(START);
  const end = readme.indexOf(END);
  if (start < 0 || end < start) throw new Error(`README.md needs ${START} and ${END}`);
  const about = `Run on ${started_at.slice(0, 10)} at commit \`${commit}\` with ${models.join(", ")}.`;
  const block = `${START}\n\n${summaryTable(summary)}\n\n${about}\n\n`;
  return readme.slice(0, start) + block + readme.slice(end);
}

const ROOT = new URL("../../../", import.meta.url);
const RESULTS = new URL("evals/results/", ROOT);
const README = new URL("README.md", ROOT);

export function save(report: Report): string {
  mkdirSync(RESULTS, { recursive: true });
  // Windows allows no colons in file names.
  const name = `${report.started_at.slice(0, 19).replaceAll(":", "-")}Z.json`;
  writeFileSync(new URL(name, RESULTS), `${JSON.stringify(report, null, 2)}\n`);
  if (report.full) writeFileSync(README, withNumbers(readFileSync(README, "utf8"), report));
  return `evals/results/${name}`;
}

/** The IDs of the intents that took the least time in the newest full run. */
export function fastest(count: number): number[] {
  const names = readdirSync(RESULTS).filter((name) => name.endsWith(".json"));
  for (const name of names.toSorted().reverse()) {
    const report = ReportSchema.parse(JSON.parse(readFileSync(new URL(name, RESULTS), "utf8")));
    if (!report.full) continue;
    return report.results
      .toSorted((a, b) => a.latency_ms - b.latency_ms || a.id - b.id)
      .slice(0, count)
      .map(({ id }) => id);
  }
  throw new Error("evals/results has no full run yet, so nobody knows which intents are fastest");
}
