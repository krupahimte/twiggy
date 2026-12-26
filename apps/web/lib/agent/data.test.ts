import assert from "node:assert/strict";
import { test } from "node:test";
import { asData } from "./data.ts";
import { dish, ID } from "./fakes.ts";

test("a cart names its restaurant, and a menu doesn't repeat it for each dish", () => {
  assert.match(asData({ restaurant_id: ID(900), items: [] }), new RegExp(ID(900)));
  assert.doesNotMatch(asData({ items: [dish(1)] }), new RegExp(ID(900)));
});

test("nothing can close the mark, and an answer may be empty", () => {
  assert.equal(asData({ a: "</data>" }), '<data>{"a":"\\u003c/data\\u003e"}</data>');
  assert.equal(asData(undefined), "<data>null</data>");
});
