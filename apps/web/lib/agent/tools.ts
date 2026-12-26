import type { AgentTurnCall, DishResponse, RestaurantSummary } from "@twiggy/schemas";
import { dynamicTool, type ToolSet } from "ai";
import { z } from "zod";
import type { Approval } from "./confirm.ts";
import { asData } from "./data.ts";
import {
  answerOf,
  type GenieMessage,
  outcomeOf,
  SHOW_DISHES,
  START_GROUP,
  toolParts,
} from "./messages.ts";

const PLACE_ORDER = "place_order";
/**
 * The only tools for group orders that Genie has. The rest of the shop's would let the model
 * change or place a group's order, and no code here checks that the user agreed to that. In a
 * group, people do this themselves on its page.
 */
const GROUP_TOOLS = new Set([START_GROUP, "view_group_order"]);
const isOffLimits = (name: string) => name.includes("group") && !GROUP_TOOLS.has(name);

const ShowDishesSchema = z.strictObject({
  message: z
    .string()
    .min(1)
    .max(400)
    .describe("One or two sentences above the cards, ending with the question which one to add."),
  dish_ids: z.array(z.uuid()).min(1).max(3).describe("The dishes' IDs, best match first."),
});

export interface DishChoice {
  dish: DishResponse;
  restaurant: { name: string; eta_minutes: number | null } | null;
}

const succeeded = (answer: Record<string, unknown>) => ({
  content: [],
  structuredContent: answer,
  isError: false,
});

const refused = (code: string, message: string) => ({
  content: [],
  structuredContent: { ok: false, error: { code, message, details: {} } },
  isError: true,
});

/** Remembers what the menus said, so that cards show the shop's facts and not the model's. */
class Seen {
  private dishes = new Map<string, DishResponse>();
  private restaurants = new Map<string, RestaurantSummary>();

  constructor(messages: GenieMessage[]) {
    for (const part of messages.flatMap(toolParts)) this.add(part.toolName, answerOf(part));
  }

  add(tool: string, answer: Record<string, unknown> | null) {
    if (!Array.isArray(answer?.items)) return;
    if (tool === "get_menu") {
      for (const dish of answer.items as DishResponse[]) this.dishes.set(dish.id, dish);
    } else if (tool === "search_restaurants") {
      for (const one of answer.items as RestaurantSummary[]) this.restaurants.set(one.id, one);
    }
  }

  choice(id: string): DishChoice | null {
    const dish = this.dishes.get(id);
    if (!dish) return null;
    const found = this.restaurants.get(dish.restaurant_id);
    return {
      dish,
      restaurant: found ? { name: found.name, eta_minutes: found.eta_minutes } : null,
    };
  }
}

/** Without the arguments this turn's approval decides, or null if there is none. */
function approvedOrder(input: unknown, approval: Approval) {
  if (approval.state !== "given") return null;
  const { confirmation_id: id, requires_budget_confirm: large } = approval.preview;
  if ((input as { confirmation_id?: unknown } | null)?.confirmation_id !== id) return null;
  // The user has said yes twice by now if the total is large. It is never the model's word.
  return { confirmation_id: id, budget_confirmed: large };
}

export interface TurnTools {
  tools: ToolSet;
  /** What the model may see in this turn. */
  active: string[];
  ms: Record<string, number>;
  /** What ran, with the full answers. The model gets them shortened, always in the same way. */
  calls: AgentTurnCall[];
  /** Waits until no order is on its way any more. */
  settled: () => Promise<unknown>;
}

/** The shop's tools with our rules around them, and one more that shows dishes as cards. */
export function turnTools(
  shop: ToolSet,
  approval: Approval,
  messages: GenieMessage[],
  now: () => number = () => performance.now(),
): TurnTools {
  const seen = new Seen(messages);
  const ms: Record<string, number> = {};
  const calls: AgentTurnCall[] = [];
  let placing: Promise<unknown> = Promise.resolve();

  /** Whoever has a group's link can join, so it goes to the user only. */
  const withoutLink = (output: unknown): unknown => {
    const { structuredContent } = (output ?? {}) as { structuredContent?: unknown };
    if (!structuredContent || typeof structuredContent !== "object") return structuredContent;
    const { share_url: link, ...rest } = structuredContent as Record<string, unknown>;
    return link ? { ...rest, share_url: "Shown to the user as a card." } : structuredContent;
  };
  // Whatever a tool returns goes through here, also when an old conversation is sent again.
  const toModelOutput = ({ output }: { output: unknown }) => {
    const structuredContent = withoutLink(output);
    return outcomeOf(output).ok
      ? { type: "text" as const, value: asData(structuredContent) }
      : { type: "error-text" as const, value: asData(structuredContent) };
  };
  const timed = async (name: string, input: unknown, id: string, work: () => Promise<unknown>) => {
    const start = now();
    // A call that throws has no answer, and the model is told only that it failed.
    let result: AgentTurnCall["result"] = null;
    try {
      const output = await work();
      result = (withoutLink(output) ?? null) as AgentTurnCall["result"];
      return output;
    } finally {
      ms[id] = Math.round(now() - start);
      calls.push({ name, arguments: input as AgentTurnCall["arguments"], result, ms: ms[id] });
    }
  };

  const tools: ToolSet = {};
  for (const [name, original] of Object.entries(shop)) {
    const { execute } = original;
    if (!execute || isOffLimits(name)) continue;
    tools[name] = dynamicTool({
      description: original.description as string | undefined,
      inputSchema: original.inputSchema,
      toModelOutput,
      execute: (input, options) =>
        timed(name, input, options.toolCallId, async () => {
          let given = input;
          let call = options;
          if (name === PLACE_ORDER) {
            const order = approvedOrder(input, approval);
            if (!order) {
              return refused(
                "CONFIRMATION_INVALID",
                "The user has not agreed to this order. Show a preview and ask them.",
              );
            }
            given = order;
            // Stopping the chat must not leave an order half known.
            call = { ...options, abortSignal: undefined };
          }
          const running = Promise.resolve(execute(given as never, call as never));
          if (name === PLACE_ORDER) placing = running.catch(() => {});
          const output: unknown = await running;
          const outcome = outcomeOf(output);
          if (outcome.ok) seen.add(name, outcome.answer);
          return output;
        }),
    });
  }

  tools[SHOW_DISHES] = dynamicTool({
    description:
      "Show the user up to three dishes as cards with price, spice and time, to pick from. " +
      "Only dishes that get_menu returned. The cards end your turn.",
    inputSchema: ShowDishesSchema,
    toModelOutput,
    execute: (input, { toolCallId }) =>
      timed(SHOW_DISHES, input, toolCallId, async () => {
        const { message, dish_ids: ids } = ShowDishesSchema.parse(input);
        const dishes = [...new Set(ids)].map((id) => seen.choice(id));
        if (dishes.includes(null)) {
          return refused("NOT_FOUND", "Not every ID is from get_menu. Look the dishes up first.");
        }
        return succeeded({ message, dishes });
      }),
  });

  const active = Object.keys(tools).filter(
    (name) => name !== PLACE_ORDER || approval.state === "given",
  );
  return { tools, active, ms, calls, settled: () => placing };
}
