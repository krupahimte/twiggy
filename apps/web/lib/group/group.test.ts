import assert from "node:assert/strict";
import { test } from "node:test";
import { blockReason, initialsOf, peopleIn, splitShared } from "./group.ts";

test("everyone pays the same part, and nothing gets lost", () => {
  assert.deepEqual(splitShared(4000, 3), [1334, 1333, 1333]);
  assert.deepEqual(splitShared(2, 3), [1, 1, 0]);
  assert.deepEqual(splitShared(0, 1), [0]);
});

test("initials work for any name", () => {
  assert.equal(initialsOf("  asha   rao kapoor "), "AK");
  assert.equal(initialsOf("Ravi"), "R");
  assert.equal(initialsOf("𝒜sha"), "𝒜");
});

test("ten people have ten colors, and shared dishes belong to nobody", () => {
  const participants = Array.from({ length: 10 }, (_, i) => ({
    id: `p${i}`,
    name: `Friend ${i}`,
    is_host: i === 0,
    diet: "veg" as const,
    allergens: null,
    left_at: null,
  }));
  const item = { dish_id: "d", dish_name: "Dal", quantity: 1, price_paise: 100 };
  const people = peopleIn({
    id: "g",
    status: "open",
    restaurant: { id: "r", name: "Here" },
    expires_at: "2026-12-27T10:00:00Z",
    participants,
    items: [
      { ...item, id: "1", participant_id: "p1", is_shared: false },
      { ...item, id: "2", participant_id: "p1", is_shared: true },
    ],
    my_participant_id: "p1",
    max_participants: 10,
    totals_by_participant_paise: { p1: 100 },
    shared_total_paise: 100,
    grand_total_paise: 200,
  });
  assert.equal(new Set(people.map(({ color }) => color.fill)).size, 10);
  assert.deepEqual(
    people.filter(({ isMe }) => isMe).map(({ items, own, share }) => [items.length, own, share]),
    [[1, 100, 10]],
  );
});

test("a block names the person it protects, but not what they keep to themselves", () => {
  const block = (code: string, details: Record<string, unknown>) =>
    Object.assign(new Error("From the API."), { code, details });
  const who = { participant_id: "p1", participant_name: "Priya" };
  const allergy = block("GUARDRAIL_ALLERGEN", { ...who, allergens: ["peanut"] });
  assert.match(blockReason(allergy, "p0") ?? "", /Priya.*peanuts/);
  assert.equal(blockReason(allergy, "p1"), "From the API.");
  assert.match(
    blockReason(block("GUARDRAIL_ALLERGEN", { ...who, reason: "private" }), "p0") ?? "",
    /Priya/,
  );
  assert.match(blockReason(block("GUARDRAIL_DIET", { ...who, diet: "jain" }), "p0") ?? "", /Jain/);
  assert.equal(blockReason(block("GROUP_CLOSED", {}), "p0"), null);
  assert.equal(blockReason(new Error("no"), "p0"), null);
});
