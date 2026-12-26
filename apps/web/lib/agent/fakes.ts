// Stand-ins for the unit tests: a shop with real shapes, and a model that follows a script.
import type {
  AgentCompletionRequest,
  AgentCompletionResponse,
  AgentTurnLogRequest,
  DishResponse,
  OrderPreviewResponse,
  ProfileResponse,
} from "@twiggy/schemas";
import { dynamicTool, jsonSchema, readUIMessageStream, type ToolSet } from "ai";
import type { GenieMessage } from "./messages.ts";
import { routerModel } from "./model.ts";
import { runTurn } from "./turn.ts";
import { type Asked, turnLog } from "./turn-log.ts";

export const ID = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

export const PROFILE: ProfileResponse = {
  diet: "veg",
  allergens: ["peanut"],
  city: "Pune",
  has_address: true,
  default_budget_paise: 50_000,
  voice_enabled: false,
  voice_choice: "default",
};

export const dish = (n: number): DishResponse => ({
  id: ID(n),
  restaurant_id: ID(900),
  name: `Paneer ${n}`,
  description: null,
  cuisine: "North Indian",
  rating: 4.5,
  price_paise: 20_000 + n * 100,
  is_veg: true,
  is_jain: false,
  is_eggetarian: true,
  allergens: ["dairy"],
  spice_level: 3,
  prep_time_min: 15,
  is_available: true,
});

export const preview = (n: number, total = 25_000): OrderPreviewResponse => ({
  confirmation_id: ID(n),
  expires_at: "2026-12-27T10:02:00Z",
  total_paise: total,
  restaurant: { id: ID(900), name: "Masala Kitchen 17" },
  items: [{ id: ID(1), dish_id: ID(1), dish_name: "Paneer 1", quantity: 1, price_paise: total }],
  eta_minutes: 30,
  requires_budget_confirm: total > 200_000,
  budget_cap_paise: 200_000,
});

export const good = (answer: unknown) => ({
  content: [],
  structuredContent: answer,
  isError: false,
});

export const bad = (code: string, message: string) => ({
  content: [],
  structuredContent: { ok: false, error: { code, message, details: {} } },
  isError: true,
});

type Answers = Record<string, (input: never) => unknown>;

/** The tools as the MCP client would give them, and a list of the calls that reached them. */
export function fakeShop(answers: Answers) {
  const calls: { name: string; input: unknown; signal?: AbortSignal }[] = [];
  const tools: ToolSet = {};
  for (const [name, answer] of Object.entries(answers)) {
    tools[name] = dynamicTool({
      description: name,
      inputSchema: jsonSchema({ type: "object" }),
      execute: async (input, { abortSignal }) => {
        calls.push({ name, input, signal: abortSignal });
        return answer(input as never);
      },
    });
  }
  return { tools, calls };
}

export const MENU: Answers = {
  search_restaurants: () =>
    good({ items: [{ id: ID(900), name: "Masala Kitchen 17", eta_minutes: null }] }),
  get_menu: () => good({ items: [dish(1), dish(2), dish(3)] }),
  add_to_cart: () => good({ items: [] }),
  preview_order: () => good(preview(50)),
  place_order: () => good({ id: ID(70), status: "PLACED" }),
};

type Step = string | { tool: string; with?: Record<string, unknown> }[];

const answered = (step: Step, n: number): AgentCompletionResponse => ({
  provider: "gemini",
  model: "fake",
  text: typeof step === "string" ? step : "",
  tool_calls:
    typeof step === "string"
      ? []
      : step.map((call, i) => ({
          // As Groq does, which counts from zero every time.
          id: `call_${i}`,
          name: call.tool,
          arguments: (call.with ?? {}) as Record<string, never>,
          signature: `signed-${n}`,
        })),
  cut_off: false,
  input_tokens: 1,
  output_tokens: 1,
});

let messageIds = 0;
export const user = (text: string): GenieMessage => ({
  id: `u${messageIds++}`,
  role: "user",
  parts: [{ type: "text", text }],
});

export const genie = (...parts: GenieMessage["parts"]): GenieMessage => ({
  id: `a${messageIds++}`,
  role: "assistant",
  parts,
});

export const says = (text: string): GenieMessage["parts"][number] => ({ type: "text", text });

export const used = (
  toolName: string,
  output: unknown,
  input: unknown = {},
): GenieMessage["parts"][number] => ({
  type: "dynamic-tool",
  toolName,
  toolCallId: `${toolName}-${messageIds++}`,
  state: "output-available",
  input,
  output,
});

/** Runs one message through the whole loop. The model gives one step of the script at a time. */
export async function turn(
  messages: GenieMessage[],
  script: Step[] | ((request: AgentCompletionRequest, step: number) => Step | Promise<Step>),
  {
    answers = MENU,
    signal = new AbortController().signal,
    turnMs = 5_000,
    memories = [] as string[],
    spoken = false,
  } = {},
) {
  const { tools, calls } = fakeShop(answers);
  const asked: AgentCompletionRequest[] = [];
  let done = 0;
  const record: Asked[] = [];
  let log: AgentTurnLogRequest | null = null;
  const stream = runTurn({
    model: routerModel(async (request) => {
      asked.push(request);
      const n = asked.length - 1;
      const step = typeof script === "function" ? await script(request, n) : script[n];
      if (step === undefined) throw new Error("the script has ended");
      const answer = answered(step, n);
      record.push({ body: request, answer });
      return answer;
    }),
    shop: tools,
    profile: PROFILE,
    memories,
    messages,
    signal,
    spoken,
    turnMs,
    graceMs: 200,
    onDone: async (did) => {
      done += 1;
      log = turnLog({ chat: ID(1), voice: ID(2) }, messages, record, did, 5);
    },
  });
  let reply: GenieMessage | undefined;
  const errors: unknown[] = [];
  for await (const message of readUIMessageStream<GenieMessage>({
    stream,
    onError: (error) => errors.push(error),
  })) {
    reply = message;
  }
  return {
    reply,
    log: log as AgentTurnLogRequest | null,
    calls,
    asked,
    errors,
    done: () => done,
    names: calls.map(({ name }) => name),
  };
}
