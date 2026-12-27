import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { agrees, decide, isEcho } from "./phrases.ts";

const FILE = "../../../../packages/eval/voice_intents/confirmations.json";
const cases = JSON.parse(readFileSync(new URL(FILE, import.meta.url), "utf8")) as Record<
  "phrases" | "agree" | "near_misses" | "background_noise" | "own_voice",
  string[]
>;
const { phrases } = cases;
const heard = (text: string, over: string | null = null, confidence = 0.9) =>
  decide({ text, confidence, over }, true, phrases);

test("the page and the API agree on what a yes is", () => {
  for (const said of cases.agree) assert.ok(agrees(said, phrases), said);
  for (const kind of ["near_misses", "background_noise", "own_voice"] as const) {
    for (const said of cases[kind]) assert.ok(!agrees(said, phrases), said);
  }
});

test("only a clear phrase, said into silence, confirms", () => {
  for (const said of cases.agree) assert.equal(heard(said), "confirm", said);
  for (const kind of ["near_misses", "background_noise", "own_voice"] as const) {
    for (const said of cases[kind]) assert.notEqual(heard(said), "confirm", said);
  }
  const spoken = "Say confirm to place the order, or edit to change it.";
  // Our own voice, and a real yes that came while we spoke.
  assert.equal(heard("confirm", spoken), "ignore");
  assert.equal(heard("yes", spoken), "repeat");
  assert.equal(heard("yes", null, 0.45), "repeat");
  // Some browsers don't say how sure they are.
  assert.equal(heard("yes", null, 0), "confirm");
});

test("what would order in the text chat is asked for again", () => {
  for (const said of ["yeah", "go ahead", "place it"]) assert.equal(heard(said), "repeat", said);
});

test("everything else goes to Genie, or nowhere", () => {
  assert.equal(heard("edit"), "edit");
  assert.equal(heard("yes but make it two"), "send");
  assert.equal(heard("two more rotis", null, 0.2), "repeat");
  assert.equal(heard(" . "), "ignore");
  // Without a preview, a yes answers Genie's question.
  assert.equal(decide({ text: "yes", confidence: 0.9, over: null }, false, phrases), "send");
});

test("an echo is any piece of what was said, and only whole words", () => {
  assert.ok(isEcho("place the ORDER", "Say confirm to place the order."));
  assert.ok(!isEcho("firm", "Say confirm."));
});
