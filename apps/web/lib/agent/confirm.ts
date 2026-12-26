import type { OrderPreviewResponse } from "@twiggy/schemas";
import {
  answerOf,
  CART_TOOLS,
  type GenieMessage,
  placedIn,
  previewOf,
  textOf,
  toolParts,
} from "./messages.ts";

// Each of these is a yes on its own.
const YES = [
  "place the order",
  "place my order",
  "place order",
  "place it",
  "order kar do",
  "order kar",
  "haan kar do",
  "haan kar de",
  "go ahead",
  "confirmed",
  "confirm",
  "haan",
  "yes",
  "yeah",
  "yep",
];
// These add nothing to a yes, and are none by themselves.
const FILLER = new Set(["please", "ok", "okay", "sure", "it", "the", "order", "now", "genie"]);

/**
 * Whether a message agrees and says nothing else. "Yes, but make it two" is not a yes to what was
 * shown, so any word we don't know makes it a no.
 */
export function isYes(text: string): boolean {
  let rest = ` ${text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim()} `;
  const before = rest;
  for (const phrase of YES) rest = rest.replaceAll(` ${phrase} `, "  ");
  if (rest === before) return false;
  return rest
    .split(" ")
    .filter(Boolean)
    .every((word) => FILLER.has(word));
}

export type Approval =
  | { state: "none" }
  /** They agreed once, but this total needs a second yes. */
  | { state: "ask_again"; preview: OrderPreviewResponse }
  | { state: "given"; preview: OrderPreviewResponse };

const NONE: Approval = { state: "none" };

/** The last preview in a message, unless the cart changed after it. */
function lastPreview(message: GenieMessage): OrderPreviewResponse | "changed" | null {
  for (const part of toolParts(message).reverse()) {
    const preview = previewOf(part);
    if (preview) return preview;
    if (CART_TOOLS.has(part.toolName) && answerOf(part)) return "changed";
  }
  return null;
}

/**
 * Decides whether the user has agreed to an order, from their own words and before the model runs.
 * Nothing a menu says, and nothing the model claims, can therefore place one.
 */
export function approvalIn(messages: GenieMessage[]): Approval {
  let yeses = 0;
  for (const message of [...messages].reverse()) {
    if (message.role === "user") {
      if (!isYes(textOf(message))) return NONE;
      yeses += 1;
      continue;
    }
    if (yeses === 0) return NONE;
    const preview = lastPreview(message);
    if (preview === "changed") return NONE;
    if (!preview) continue;
    // The button on the card may have placed it already.
    if (placedIn(messages).some((p) => p.confirmation_id === preview.confirmation_id)) return NONE;
    const needed = preview.requires_budget_confirm ? 2 : 1;
    return { state: yeses >= needed ? "given" : "ask_again", preview };
  }
  return NONE;
}
