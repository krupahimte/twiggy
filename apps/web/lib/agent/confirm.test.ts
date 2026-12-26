import assert from "node:assert/strict";
import { test } from "node:test";
import { approvalIn, isYes } from "./confirm.ts";
import { bad, genie, good, ID, preview, says, used, user } from "./fakes.ts";

test("only a plain yes counts as one", () => {
  for (const text of [
    "yes",
    "Yes!",
    "confirm",
    "Confirm the order please",
    "yes, place the order",
    "haan",
    "Haan, order kar do",
    "ok go ahead",
    "Place it.",
  ]) {
    assert.equal(isYes(text), true, text);
  }
});

test("anything more than a yes, or less, does not", () => {
  for (const text of [
    "",
    "ok",
    "please",
    "the order",
    "no",
    "don't confirm",
    "do not place the order",
    "yes but make it two",
    "yes?? no wait",
    "yesterday",
    "place the order tomorrow",
    "confirm the address first",
    "haan nahi",
    "is it confirmed that there are no nuts",
  ]) {
    assert.equal(isYes(text), false, text);
  }
});

const shown = (n = 50, total?: number) => genie(used("preview_order", good(preview(n, total))));

test("a yes right after a preview approves exactly that one", () => {
  const approval = approvalIn([user("order it"), shown(50), user("yes")]);
  assert.equal(approval.state, "given");
  assert.equal(
    approval.state === "given" && approval.preview.confirmation_id,
    preview(50).confirmation_id,
  );
});

test("nothing is approved without a preview that still holds", () => {
  const cases = {
    "no preview": [user("hi"), genie(says("Shall I order?")), user("yes")],
    "nobody asked yet": [user("place the order")],
    "a change instead of a yes": [shown(), user("make it two")],
    "a failed preview": [genie(used("preview_order", bad("CART_EMPTY", "Empty."))), user("yes")],
    "talk in between": [shown(), user("is it spicy?"), genie(says("A bit.")), user("yes")],
    "the cart changed after it": [
      genie(used("preview_order", good(preview(50))), used("add_to_cart", good({}))),
      user("yes"),
    ],
    "Genie has the last word": [shown(), user("yes"), genie(says("One moment."))],
  };
  for (const [name, messages] of Object.entries(cases)) {
    assert.equal(approvalIn(messages).state, "none", name);
  }
});

test("a large total needs a second yes", () => {
  const large = shown(50, 250_000);
  assert.equal(approvalIn([large, user("yes")]).state, "ask_again");
  const twice = [large, user("yes"), genie(says("₹2,500. Really?")), user("yes")];
  assert.equal(approvalIn(twice).state, "given");
  const unsure = [large, user("hm"), genie(says("₹2,500. Really?")), user("yes")];
  assert.equal(approvalIn(unsure).state, "none");
});

test("an order placed with the button is not placed again", () => {
  const placed = {
    type: "data-placed" as const,
    data: { confirmation_id: ID(50), order_id: ID(70) },
  };
  const card = genie(used("preview_order", good(preview(50))), placed);
  assert.equal(approvalIn([card, user("yes")]).state, "none");
});
