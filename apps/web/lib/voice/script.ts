import type { OrderPreviewResponse } from "@twiggy/schemas";
import {
  answerOf,
  type GenieMessage,
  previewOf,
  SHOW_DISHES,
  START_GROUP,
  toolParts,
} from "../agent/messages.ts";
import type { DishChoice } from "../agent/tools.ts";
import { t } from "../strings.ts";

/** An amount as one says it, without a symbol that some voices skip. */
export const spokenRupees = (paise: number) =>
  t.voice.rupees(Math.round(paise / 100).toLocaleString("en-IN"));

const listed = (parts: string[]) =>
  parts.length > 1
    ? `${parts.slice(0, -1).join(", ")} ${t.voice.and} ${parts.at(-1)}`
    : (parts[0] ?? "");

export function sayPreview(preview: OrderPreviewResponse, phrases: string[]): string {
  const { items, restaurant, total_paise: total, eta_minutes: eta } = preview;
  const dishes = listed(items.map((item) => `${item.quantity} ${item.dish_name}`));
  return `${t.voice.preview(dishes, restaurant.name, spokenRupees(total), eta)} ${t.voice.askSpoken(phrases[0] ?? "")}`;
}

/** What to say about a reply. The cards on the screen have words too. */
export function sayReply(message: GenieMessage, phrases: string[]): string {
  const said: string[] = [];
  for (const part of message.parts) {
    if (part.type === "text" && part.text.trim()) said.push(part.text.trim());
    if (part.type !== "dynamic-tool") continue;
    if (part.toolName === START_GROUP && answerOf(part)) said.push(t.voice.groupStarted);
    if (part.toolName !== SHOW_DISHES) continue;
    const { message: text, dishes } = (answerOf(part) ?? {}) as {
      message?: string;
      dishes?: DishChoice[];
    };
    if (!text || !dishes) continue;
    const names = dishes.map(({ dish }) => `${dish.name}, ${spokenRupees(dish.price_paise)}`);
    said.push(`${names.join(". ")}. ${text}`);
  }
  const preview = toolParts(message).map(previewOf).filter(Boolean).at(-1);
  if (preview) said.push(sayPreview(preview, phrases));
  return said.join("\n");
}
