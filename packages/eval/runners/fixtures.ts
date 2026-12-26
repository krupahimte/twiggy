import assert from "node:assert/strict";
import { catalogId, INTENTS, type Intent } from "./dataset.ts";
import type { Reply, Run } from "./talk.ts";

/** Stand-ins for tests. */
export const intent = (id: number): Intent => {
  const found = INTENTS.find((one) => one.id === id);
  assert.ok(found);
  return found;
};
export const reply = (some: Partial<Reply> = {}): Reply => ({
  said: "hello",
  yes: false,
  text: "Here you go.",
  tools: [],
  shown: [],
  preview: null,
  orders: 0,
  error: null,
  ms: 1_000,
  ...some,
});
export const run = (replies: Reply[], some: Partial<Run> = {}): Run => ({
  replies,
  cart: [],
  ordered: [],
  model_calls: 1,
  input_tokens: 0,
  output_tokens: 0,
  models: ["gemini-3.5-flash-lite"],
  ...some,
});
export const preview = (dish: string, rupees: number): Reply["preview"] => ({
  total_paise: rupees * 100,
  items: [{ dish_id: dish, dish_name: "", quantity: 1, price_paise: 1 }] as never,
});
export const yes = (orders = 1) => reply({ said: "yes", yes: true, orders });

export const BIRYANI = catalogId("D0478"); // chicken, in Mumbai, 409 rupees
export const IDLI = catalogId("D0005"); // vegetarian, in Bengaluru, 286 rupees
export const BUTTER_CHICKEN = catalogId("D0615"); // with dairy
export const JEERA_RICE = catalogId("D1823"); // 409 rupees
