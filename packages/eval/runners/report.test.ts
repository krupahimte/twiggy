import assert from "node:assert/strict";
import { test } from "node:test";
import { BIRYANI, intent, reply, run } from "./fixtures.ts";
import {
  costOf,
  percentile,
  type Report,
  summarize,
  summaryTable,
  toResult,
  withNumbers,
} from "./report.ts";
import { score } from "./score.ts";

test("adds up the numbers", () => {
  assert.equal(percentile([4, 1, 3, 2], 0.5), 2);
  assert.equal(percentile([4, 1, 3, 2], 0.95), 4);
  const played = run([reply({ shown: [BIRYANI] })], {
    input_tokens: 1_000_000,
    output_tokens: 1_000_000,
  });
  assert.equal(costOf(played), 2.8);
  assert.throws(() => costOf(run([], { models: ["another"] })), /another/);
  const results = [intent(7), intent(15)].map((one) => toResult(one, played, score(one, played)));
  const summary = summarize(results);
  assert.equal(summary.success_rate, 0.5);
  assert.equal(summary.total_cost_usd, 5.6);
});

test("all rows of the table are equally wide", () => {
  const rows = summaryTable(summarize([])).split("\n");
  assert.equal(rows.length, 8);
  assert.equal(new Set(rows.map(({ length }) => length)).size, 1);
});

test("only the part between the markers changes in the readme", () => {
  const report = { summary: summarize([]), started_at: "2026-01-02T", commit: "abc", models: [] };
  const before = "# One\n<!-- eval:start -->old<!-- eval:end -->\ntwo\n";
  const after = withNumbers(before, report as unknown as Report);
  assert.ok(after.startsWith("# One\n<!-- eval:start -->"));
  assert.ok(after.endsWith("<!-- eval:end -->\ntwo\n"));
  assert.ok(!after.includes("old"));
  assert.throws(() => withNumbers("nothing", report as unknown as Report), /README/);
});
