import assert from "node:assert/strict";
import { test } from "node:test";
import { dish, genie, good, preview, used } from "../agent/fakes.ts";
import { sayReply } from "./script.ts";
import { pickVoice, sentencesOf } from "./speaker.ts";

test("a preview is read out with everything one agrees to", () => {
  const said = sayReply(genie(used("preview_order", good(preview(50, 62_000)))), ["confirm"]);
  assert.equal(
    said,
    "1 Paneer 1, from Masala Kitchen 17. 620 rupees, in about 30 minutes. Say confirm to place the order, or edit to change it.",
  );
});

test("dishes to pick from are named before the question", () => {
  const dishes = [1, 2].map((n) => ({ dish: dish(n), restaurant: null }));
  const said = sayReply(genie(used("show_dishes", good({ message: "Which one?", dishes }))), []);
  assert.equal(said, "Paneer 1, 201 rupees. Paneer 2, 202 rupees. Which one?");
});

test("long texts are cut at the ends of sentences", () => {
  assert.deepEqual(sentencesOf("Rs 4.5 each. Fine?\nYes"), ["Rs 4.5 each.", "Fine?", "Yes"]);
});

test("the voice fits the wish first, and India second", () => {
  const voices = [
    { name: "Microsoft Hemant", lang: "hi-IN" },
    { name: "Google UK English Female", lang: "en-GB" },
    { name: "Google UK English Male", lang: "en-GB" },
    { name: "Microsoft Heera", lang: "en-IN" },
  ];
  assert.equal(pickVoice(voices, "male")?.name, "Google UK English Male");
  assert.equal(pickVoice(voices, "female")?.name, "Microsoft Heera");
  assert.equal(pickVoice(voices, "default")?.name, "Microsoft Heera");
  assert.equal(pickVoice(voices.slice(0, 1), "default"), undefined);
});
