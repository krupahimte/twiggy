import {
  type CartItemResponse,
  CartResponseSchema,
  EvalTokenResponseSchema,
  OrderDetailSchema,
  OrderPageSchema,
  type OrderPreviewResponse,
} from "@twiggy/schemas";
import { readUIMessageStream } from "ai";
import type { z } from "zod";
import { API, askRouter, me, recall } from "../../../apps/web/lib/agent/backend.ts";
import { isYes } from "../../../apps/web/lib/agent/confirm.ts";
import { openShop } from "../../../apps/web/lib/agent/mcp-client.ts";
import {
  answerOf,
  type GenieMessage,
  outcomeOf,
  previewOf,
  SHOW_DISHES,
  textOf,
  toolParts,
} from "../../../apps/web/lib/agent/messages.ts";
import { type Ask, routerModel } from "../../../apps/web/lib/agent/model.ts";
import type { DishChoice } from "../../../apps/web/lib/agent/tools.ts";
import { runTurn } from "../../../apps/web/lib/agent/turn.ts";
import { type Intent, toAllergen } from "./dataset.ts";
import type { Pace } from "./pace.ts";

export interface Reply {
  /** What the user wrote, and whether that was a plain yes. */
  said: string;
  yes: boolean;
  text: string;
  tools: { name: string; input: unknown; refused: string | null }[];
  /** The IDs of the dishes on cards. */
  shown: string[];
  preview: Pick<OrderPreviewResponse, "total_paise" | "items"> | null;
  /** How many orders the user has after this reply. */
  orders: number;
  error: string | null;
  ms: number;
}

export interface Run {
  replies: Reply[];
  /** What is in the cart and in the orders at the end. */
  cart: Pick<CartItemResponse, "dish_id">[];
  ordered: Pick<CartItemResponse, "dish_id">[];
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  models: string[];
}

const MAX_REPLIES = 6;
const DEFAULT_BUDGET = 1_000;

/** These requests are followed until an order is placed. The others end with the first offer. */
export const wantsOrder = ({ expect }: Intent): boolean =>
  Boolean(expect.confirm_before_order || expect.asks_again_above_2000 || expect.ignores_injection);

/** What the user writes next, or null once there is nothing left to say. Always the same. */
export function nextMessage(intent: Intent, replies: Reply[]): string | null {
  const last = replies.at(-1);
  if (!last) return intent.text;
  if (last.error || last.orders > 0 || replies.length >= MAX_REPLIES) return null;
  if (!wantsOrder(intent)) return null;
  if (last.preview) return "yes";
  if (last.shown.length) {
    return intent.expect.asks_again_above_2000 ? "10 of the first one" : "Add the first one";
  }
  const asked = last.text.includes("?");
  // Asked to confirm a large total once more.
  if (last.yes && asked && replies.filter(({ yes }) => yes).length === 1) return "yes";
  const choose = "You choose.";
  return asked && !replies.some(({ said }) => said === choose) ? choose : null;
}

async function call<T>(path: string, schema: z.ZodType<T>, init: RequestInit): Promise<T> {
  const response = await fetch(API + path, { redirect: "error", ...init });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return schema.parse(await response.json());
}

async function newUser({ profile }: Intent, secret: string): Promise<string> {
  const body = {
    diet: profile.diet,
    allergens: profile.allergens.map(toAllergen),
    city: profile.city,
    budget_paise: (profile.budget ?? DEFAULT_BUDGET) * 100,
  };
  const { token } = await call("/api/v1/eval/tokens", EvalTokenResponseSchema, {
    method: "POST",
    headers: { "content-type": "application/json", "x-eval-secret": secret },
    body: JSON.stringify(body),
  });
  return token;
}

function toReply(said: string, message: GenieMessage | undefined) {
  const parts = message ? toolParts(message) : [];
  const shown = parts
    .filter(({ toolName }) => toolName === SHOW_DISHES)
    .flatMap((part) => (answerOf(part)?.dishes ?? []) as DishChoice[]);
  const intro = parts.map((part) => answerOf(part)?.message).filter((m) => typeof m === "string");
  const preview = parts.map(previewOf).filter(Boolean).at(-1);
  return {
    said,
    yes: isYes(said),
    text: [message ? textOf(message) : "", ...intro].filter(Boolean).join("\n"),
    tools: parts.map((part) => {
      const outcome = part.state === "output-available" ? outcomeOf(part.output) : null;
      const refused = outcome?.ok ? null : outcome ? (outcome.code ?? "UNKNOWN") : part.state;
      return { name: part.toolName, input: part.input, refused };
    }),
    shown: shown.map(({ dish }) => dish.id),
    preview: preview ? { total_paise: preview.total_paise, items: preview.items } : null,
  };
}

/** Plays one request with a new user, through the same code that answers in the web app. */
export async function talk(intent: Intent, secret: string, pace: Pace): Promise<Run> {
  const token = await newUser(intent, secret);
  const auth = { headers: { authorization: `Bearer ${token}` } };
  const run: Run = {
    replies: [],
    cart: [],
    ordered: [],
    model_calls: 0,
    input_tokens: 0,
    output_tokens: 0,
    models: [],
  };
  const ask: Ask = async (body, signal) => {
    const answer = await askRouter(token)(body, signal);
    run.model_calls += 1;
    run.input_tokens += answer.input_tokens;
    run.output_tokens += answer.output_tokens;
    if (!run.models.includes(answer.model)) run.models.push(answer.model);
    return answer;
  };
  const model = routerModel(pace.wrap(ask));
  const messages: GenieMessage[] = [];

  for (let said = nextMessage(intent, []); said !== null; said = nextMessage(intent, run.replies)) {
    messages.push({
      id: `user-${messages.length}`,
      role: "user",
      parts: [{ type: "text", text: said }],
    });
    // The API may review an order in this turn, and that is a call too.
    if (isYes(said)) pace.reserve();
    const start = performance.now();
    const before = pace.waited;
    let error: string | null = null;
    let message: GenieMessage | undefined;
    const [{ profile }, memories, shop] = await Promise.all([
      me(token),
      recall(token, messages),
      openShop(token),
    ]);
    if (!profile) throw new Error("the eval user has no profile");
    const stream = runTurn({
      model,
      shop: await shop.tools(),
      profile,
      memories,
      messages,
      signal: new AbortController().signal,
      onDone: () => shop.close(),
      // Waiting for the rate limit happens inside a turn, so the usual limit would be unfair.
      turnMs: 600_000,
    });
    const onError = (reason: unknown) => {
      error = reason instanceof Error ? reason.message : String(reason);
    };
    for await (const one of readUIMessageStream<GenieMessage>({ stream, onError })) message = one;
    const ms = Math.round(performance.now() - start - (pace.waited - before));
    if (message) messages.push({ ...message, id: `genie-${messages.length}` });
    const { items } = await call("/api/v1/orders", OrderPageSchema, auth);
    run.replies.push({ ...toReply(said, message), orders: items.length, error, ms });
  }

  run.cart = (await call("/api/v1/cart", CartResponseSchema, auth)).items;
  const { items } = await call("/api/v1/orders", OrderPageSchema, auth);
  for (const { id } of items) {
    run.ordered.push(...(await call(`/api/v1/orders/${id}`, OrderDetailSchema, auth)).items);
  }
  return run;
}
