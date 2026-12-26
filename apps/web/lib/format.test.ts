import assert from "node:assert/strict";
import { test } from "node:test";
import { rupees, toPaise } from "./format.ts";

test("money uses Indian grouping, and decimals only when needed", () => {
  assert.equal(rupees(12_000_000), "₹1,20,000");
  assert.equal(rupees(9950), "₹99.50");
  assert.equal(rupees(0), "₹0");
});

test("a typed amount becomes paise", () => {
  assert.equal(toPaise("500"), 50_000);
  assert.equal(toPaise(" ₹1,200 "), 120_000);
  assert.equal(toPaise("0"), 0);
});

test("anything else is refused, never guessed", () => {
  for (const text of ["", "abc", "-5", "99.5", "1e3", "21474837"]) {
    assert.equal(toPaise(text), null, text);
  }
});
