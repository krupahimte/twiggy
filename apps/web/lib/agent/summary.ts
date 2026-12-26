import { rupees } from "../format.ts";
import { type Outcome, outcomeOf, SHOW_DISHES, type ToolPart } from "./messages.ts";

// IDs say nothing here, and the message to the user stands right below.
const SKIPPED = /(^|_)ids?$|^message$/;
const words = (key: string) => key.replace(/^is_/, "").replaceAll("_", " ");

/** The arguments in a few words, such as "paneer · max price ₹300 · veg". */
export function inputSummary(input: unknown): string {
  if (typeof input !== "object" || input === null) return "";
  return Object.entries(input)
    .flatMap(([key, value]) => {
      if (value === null || value === false || value === "" || SKIPPED.test(key)) return [];
      if (value === true) return [words(key)];
      if (typeof value === "number") {
        return key.endsWith("_paise")
          ? [`${words(key.replace(/_paise$/, ""))} ${rupees(value)}`]
          : [`${words(key)} ${value}`];
      }
      if (typeof value === "string") return [value];
      if (Array.isArray(value)) {
        const listed = value.filter((one) => typeof one === "string").join(", ");
        return listed ? [`${words(key)}: ${listed}`] : [];
      }
      return [];
    })
    .join(" · ");
}

export type ToolState = "running" | "done" | "refused" | "stopped";

/** `turnOver` is true once nothing runs any more, so a call without an answer never gets one. */
export function toolState(part: ToolPart, turnOver: boolean): ToolState {
  if (part.state === "output-available") return outcomeOf(part.output).ok ? "done" : "refused";
  if (part.state === "output-error") return "refused";
  return turnOver ? "stopped" : "running";
}

const many = (n: number, one: string, more: string) => `${n} ${n === 1 ? one : more}`;
const sum = (items: unknown[]) =>
  items.reduce<number>((total, item) => total + ((item as { quantity?: number }).quantity ?? 0), 0);

/** What came back, in one line. Null if the tool's own card shows it, or if there is no answer. */
export function outputSummary(tool: string, outcome: Outcome): string | null {
  if (!outcome.ok) return outcome.message;
  const { items, subtotal_paise: subtotal, total_paise: total, dishes } = outcome.answer;
  const list = Array.isArray(items) ? items : [];
  if (tool === "search_restaurants") return many(list.length, "restaurant", "restaurants");
  if (tool === "get_menu") return many(list.length, "dish", "dishes");
  if (tool === SHOW_DISHES && Array.isArray(dishes)) return many(dishes.length, "dish", "dishes");
  const amount = typeof total === "number" ? total : subtotal;
  if (typeof amount !== "number") return null;
  return list.length ? `${many(sum(list), "item", "items")} · ${rupees(amount)}` : rupees(amount);
}
