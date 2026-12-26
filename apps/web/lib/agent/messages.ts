import { type OrderPreviewResponse, OrderPreviewResponseSchema } from "@twiggy/schemas";
import type { DynamicToolUIPart, UIMessage } from "ai";
import { z } from "zod";

/** An order placed with the button on the card, so without the model. */
const PlacedSchema = z.object({ confirmation_id: z.uuid(), order_id: z.uuid() });
export type Placed = z.infer<typeof PlacedSchema>;

export interface TurnFacts {
  /** How long each tool call took, by its ID. */
  ms?: Record<string, number>;
}

export type GenieMessage = UIMessage<TurnFacts, { placed: Placed }>;
export type ToolPart = DynamicToolUIPart;

export const SHOW_DISHES = "show_dishes";
export const START_GROUP = "start_group_order";
/** Tools that change what is in the cart. */
export const CART_TOOLS = new Set(["add_to_cart", "update_cart_item", "remove_from_cart"]);

const ResultSchema = z.object({
  isError: z.boolean().optional(),
  structuredContent: z.record(z.string(), z.unknown()),
});
const FailureSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    details: z.record(z.string(), z.unknown()).optional(),
  }),
});

export type Outcome =
  | { ok: true; answer: Record<string, unknown> }
  | { ok: false; code: string | null; message: string | null };

/** Reads what a tool answered. A refusal, such as an allergen block, is an answer too. */
export function outcomeOf(output: unknown): Outcome {
  const result = ResultSchema.safeParse(output);
  if (!result.success) return { ok: false, code: null, message: null };
  if (!result.data.isError) return { ok: true, answer: result.data.structuredContent };
  const failure = FailureSchema.safeParse(result.data.structuredContent);
  if (!failure.success) return { ok: false, code: null, message: null };
  return { ok: false, code: failure.data.error.code, message: failure.data.error.message };
}

export const toolParts = (message: GenieMessage): ToolPart[] =>
  message.parts.filter((part) => part.type === "dynamic-tool");

export const textOf = (message: GenieMessage): string =>
  message.parts
    .flatMap((part) => (part.type === "text" ? [part.text] : []))
    .join("\n")
    .trim();

/** The answer of a call that worked, or null while it runs and after it failed. */
export function answerOf(part: ToolPart): Record<string, unknown> | null {
  if (part.state !== "output-available") return null;
  const outcome = outcomeOf(part.output);
  return outcome.ok ? outcome.answer : null;
}

export function previewOf(part: ToolPart): OrderPreviewResponse | null {
  if (part.toolName !== "preview_order") return null;
  return OrderPreviewResponseSchema.safeParse(answerOf(part)).data ?? null;
}

/** The orders of this conversation, whether confirmed with the button or in words. */
export function placedIn(messages: GenieMessage[]): Placed[] {
  return messages.flatMap((message) =>
    message.parts.flatMap((part) => {
      const found =
        part.type === "data-placed"
          ? part.data
          : part.type === "dynamic-tool" && part.toolName === "place_order"
            ? {
                order_id: answerOf(part)?.id,
                confirmation_id: (part.input as { confirmation_id?: unknown } | undefined)
                  ?.confirmation_id,
              }
            : null;
      const placed = PlacedSchema.safeParse(found);
      return placed.success ? [placed.data] : [];
    }),
  );
}
