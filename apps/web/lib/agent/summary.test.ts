import assert from "node:assert/strict";
import { test } from "node:test";
import { good, ID, preview } from "./fakes.ts";
import { outcomeOf } from "./messages.ts";
import { inputSummary, outputSummary } from "./summary.ts";

test("arguments are summed up without IDs and empty values", () => {
  const input = {
    query: "paneer",
    restaurant_id: ID(1),
    max_price_paise: 30_000,
    is_veg: true,
    is_jain: false,
    cursor: null,
    limit: 5,
    exclude_allergens: ["peanut"],
  };
  assert.equal(
    inputSummary(input),
    "paneer · max price ₹300 · veg · limit 5 · exclude allergens: peanut",
  );
  assert.equal(inputSummary({ message: "Which one?", dish_ids: [ID(1)] }), "");
  assert.equal(inputSummary({}), "");
  assert.equal(inputSummary(undefined), "");
});

test("answers are summed up in one line", () => {
  const line = (tool: string, answer: unknown) => outputSummary(tool, outcomeOf(good(answer)));
  assert.equal(line("search_restaurants", { items: [{}] }), "1 restaurant");
  assert.equal(line("get_menu", { items: [{}, {}] }), "2 dishes");
  assert.equal(line("preview_order", preview(1)), "1 item · ₹250");
  assert.equal(line("view_cart", { items: [], subtotal_paise: 0 }), "₹0");
  assert.equal(line("anything", {}), null);
});
