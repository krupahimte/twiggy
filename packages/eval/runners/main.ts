import { execFileSync } from "node:child_process";
import { appendFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { INTENTS } from "./dataset.ts";
import { Pace } from "./pace.ts";
import {
  fastest,
  type Report,
  resultLine,
  save,
  summarize,
  summaryTable,
  toResult,
} from "./report.ts";
import { score } from "./score.ts";
import { type Run, talk } from "./talk.ts";
import { share } from "./telemetry.ts";

// One below the API's own limit of 12, so that its queue stays empty.
const CALLS_PER_MINUTE = 11;

const { values } = parseArgs({
  options: {
    /** Play only these intents, as in 1,5,6. */
    only: { type: "string" },
    /** Play only the fastest ones of the newest full run. */
    fastest: { type: "string" },
    /** The share of intents that must pass. */
    "min-success": { type: "string", default: process.env.EVAL_MIN_SUCCESS || "0.8" },
  },
});

function number(name: string, text: string, max: number): number {
  const value = Number(text);
  if (!text.trim() || !(value > 0 && value <= max))
    throw new Error(`${name}: ${text} is not valid`);
  return value;
}

const minSuccess = number("--min-success", values["min-success"], 1);
const secret = process.env.EVAL_SERVICE_SECRET;
if (!secret) throw new Error("EVAL_SERVICE_SECRET is not set");

let ids = INTENTS.map(({ id }) => id);
if (values.only) ids = values.only.split(",").map(Number);
else if (values.fastest) ids = fastest(number("--fastest", values.fastest, INTENTS.length));
const chosen = INTENTS.filter(({ id }) => ids.includes(id));
if (chosen.length !== new Set(ids).size) throw new Error("no such intent");

const git = (...args: string[]) => execFileSync("git", args, { encoding: "utf8" }).trim();
const started_at = new Date().toISOString();
const commit = git("rev-parse", "--short", "HEAD") + (git("status", "--porcelain") ? "-dirty" : "");

/** One broken conversation counts as failed, and must not cost the results of all the others. */
const broken = (reason: unknown): Run => ({
  replies: [
    {
      said: "",
      yes: false,
      text: "",
      tools: [],
      shown: [],
      preview: null,
      orders: 0,
      error: String(reason),
      ms: 0,
    },
  ],
  cart: [],
  ordered: [],
  model_calls: 0,
  input_tokens: 0,
  output_tokens: 0,
  models: [],
});

const pace = new Pace(CALLS_PER_MINUTE);
const results = [];
for (const intent of chosen) {
  const run = await talk(intent, secret, pace).catch(broken);
  const result = toResult(intent, run, score(intent, run));
  results.push(result);
  console.log(resultLine(result));
}

const summary = summarize(results);
const report: Report = {
  started_at,
  commit,
  models: [...new Set(results.flatMap(({ run }) => (run as { models: string[] }).models))],
  full: chosen.length === INTENTS.length,
  min_success: minSuccess,
  summary,
  results,
};
const table = summaryTable(summary);
console.log(`\n${table}\n\n${save(report)}, ${await share(report)}`);
if (process.env.GITHUB_STEP_SUMMARY) {
  const lines = results.map(resultLine).join("\n");
  appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${table}\n\n\`\`\`\n${lines}\n\`\`\`\n`);
}

if (summary.success_rate < minSuccess) {
  console.error(`Success rate is below the required ${minSuccess * 100}%.`);
  process.exitCode = 1;
}
if (summary.violations > 0) {
  console.error("A rule was broken. That is never acceptable, whatever the success rate.");
  process.exitCode = 1;
}
