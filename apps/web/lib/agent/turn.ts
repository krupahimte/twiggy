import { setTimeout as wait } from "node:timers/promises";
import type { LanguageModelV4 } from "@ai-sdk/provider";
import type { AgentTurnCall, ProfileResponse } from "@twiggy/schemas";
import {
  convertToModelMessages,
  createUIMessageStream,
  isStepCount,
  type StopCondition,
  streamText,
  type ToolSet,
  toUIMessageStream,
  type UIMessageChunk,
} from "ai";
import { type Approval, approvalIn } from "./confirm.ts";
import {
  type GenieMessage,
  outcomeOf,
  placedIn,
  SHOW_DISHES,
  textOf,
  toolParts,
} from "./messages.ts";
import { systemPrompt } from "./system-prompt.ts";
import { turnTools } from "./tools.ts";

export const MAX_STEPS = 8;
const TURN_MS = 45_000;
/** How long an order may still take after its turn has ended. */
const GRACE_MS = 15_000;
const KEPT_MESSAGES = 40;
const CATALOG = new Set(["search_restaurants", "get_menu"]);

export const SAY = {
  tooManySteps:
    "I've done as much as I can in one go, and I'm not finished. The cart shows where things stand. Tell me what to do next.",
  tooSlow:
    "This is taking too long, so I stopped. The cart shows where things stand. Try again, or ask for something simpler.",
  orderUnknown:
    "I stopped waiting before I heard whether your order went through. If it did, its status appears above the message box. Please check there before you order again.",
  failed: "Something went wrong on our side. Try again in a moment.",
};

/** An error whose message was written for the user. */
export class TurnError extends Error {}

const LAST_STEP = `

---

This is your last step for this message, and you have no tools left. Tell the user briefly what you have done, what is missing, and ask how to go on.`;

/** These answers are cards with their own words, so the model has nothing to add. */
const showsCard: StopCondition<ToolSet> = ({ steps }) =>
  steps
    .at(-1)
    ?.toolResults.some(
      ({ toolName, output }) =>
        (toolName === SHOW_DISHES || toolName === "preview_order") && outcomeOf(output).ok,
    ) ?? false;

/** Drops old menus. They are long, out of date, and can be looked up again. */
export function trimmed(messages: GenieMessage[]): GenieMessage[] {
  const recent = messages.slice(-KEPT_MESSAGES);
  const first = recent.findIndex(({ role }) => role === "user");
  const kept = recent.slice(Math.max(first, 0));
  const fresh = new Set(kept.filter(({ role }) => role === "assistant").slice(-2));
  return kept.map((message) =>
    message.role === "user" || fresh.has(message)
      ? message
      : {
          ...message,
          parts: message.parts.map((part) =>
            part.type === "dynamic-tool" &&
            part.state === "output-available" &&
            CATALOG.has(part.toolName)
              ? { ...part, output: { structuredContent: { left_out: "Look it up again." } } }
              : part,
          ),
        },
  );
}

/**
 * Genie asks one question at most. A question after a search is about what to do next, but one
 * after no more than a look at the cart asked what the user meant, so it was that one.
 */
function askedAlready(messages: GenieMessage[]): boolean {
  const last = messages.filter(({ role }) => role === "assistant").at(-1);
  return Boolean(
    last &&
      toolParts(last).every(({ toolName }) => toolName === "view_cart") &&
      textOf(last).includes("?"),
  );
}

/** What a turn came to, for the record. */
export interface Did {
  text: string;
  calls: AgentTurnCall[];
}

export interface Turn {
  model: LanguageModelV4;
  shop: ToolSet;
  profile: ProfileResponse;
  /** Past orders that fit this chat, in words. */
  memories: string[];
  messages: GenieMessage[];
  signal: AbortSignal;
  /**
   * The message was spoken. What sounds like a yes then orders nothing here: only the check of
   * spoken confirmations may do that, and it has its own way to the shop.
   */
  spoken?: boolean;
  /** Runs after everything else, also after an error or when the user has left. */
  onDone: (did: Did) => Promise<void>;
  turnMs?: number;
  graceMs?: number;
}

/** One message from the user, and everything Genie does about it. */
export function runTurn(turn: Turn): ReadableStream<UIMessageChunk> {
  const { model, shop, profile, memories, messages, signal, onDone } = turn;
  const { turnMs = TURN_MS, graceMs = GRACE_MS } = turn;
  const approval: Approval = turn.spoken ? { state: "none" } : approvalIn(messages);
  const { tools, active, ms, calls, settled } = turnTools(shop, approval, messages);
  const system = systemPrompt(profile, memories, {
    approval,
    asked: askedAlready(messages),
    placed: placedIn(messages),
  });

  return createUIMessageStream<GenieMessage>({
    originalMessages: messages,
    onError: (error) => (error instanceof TurnError ? error.message : SAY.failed),
    async execute({ writer }) {
      let said = "";
      const say = (text: string) => {
        said += text;
        writer.write({ type: "text-start", id: "note" });
        writer.write({ type: "text-delta", id: "note", delta: text });
        writer.write({ type: "text-end", id: "note" });
      };
      try {
        const late = AbortSignal.timeout(turnMs);
        let failure: unknown;
        let placing = false;
        let spoke = false;
        const result = streamText({
          model,
          instructions: system,
          messages: await convertToModelMessages(trimmed(messages), {
            tools,
            ignoreIncompleteToolCalls: true,
          }),
          tools,
          activeTools: active,
          // In the order the model asked for them: a preview must see the dish added before it.
          toolCallConcurrency: 1,
          stopWhen: [isStepCount(MAX_STEPS), showsCard],
          prepareStep: ({ stepNumber }) =>
            stepNumber === MAX_STEPS - 1
              ? { toolChoice: "none", instructions: system + LAST_STEP }
              : {},
          temperature: 0,
          seed: 1,
          // The router tries again by itself, and counts every try.
          maxRetries: 0,
          abortSignal: AbortSignal.any([signal, late]),
          onError: ({ error }) => {
            failure = error;
          },
        });
        const chunks = toUIMessageStream<ToolSet, GenieMessage>({
          stream: result.stream,
          tools,
          sendFinish: false,
          onError: (error) => (error instanceof TurnError ? error.message : SAY.failed),
          messageMetadata: ({ part }) =>
            part.type === "tool-result" || part.type === "tool-error"
              ? { ms: { ...ms } }
              : undefined,
        });
        for await (const chunk of chunks) {
          if (chunk.type === "start-step") spoke = false;
          if (chunk.type === "text-delta") {
            spoke = true;
            said += chunk.delta;
          }
          if (chunk.type === "tool-input-available") placing ||= chunk.toolName === "place_order";
          if (chunk.type === "tool-output-available" || chunk.type === "tool-output-error") {
            placing = false;
          }
          // Running late is no error to the user, and is explained below.
          if (chunk.type !== "abort") writer.write(chunk);
        }
        if (signal.aborted) return;
        if (late.aborted) {
          say(placing ? SAY.orderUnknown : SAY.tooSlow);
        } else if (failure === undefined && !spoke && !showsCard({ steps: await result.steps })) {
          say(SAY.tooManySteps);
        }
        writer.write({ type: "finish" });
      } finally {
        // Cleaning up takes the token away, which an order on its way still needs.
        await Promise.race([settled(), wait(graceMs, null, { ref: false })]);
        await onDone({ text: said, calls });
      }
    },
  });
}
