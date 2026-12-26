import type { GroupItemResponse, GroupParticipantResponse, GroupResponse } from "@twiggy/schemas";
import { t } from "../strings.ts";

// Written out, because Tailwind only finds whole class names.
const COLORS = [
  { fill: "bg-participant-1", line: "border-participant-1", css: "var(--color-participant-1)" },
  { fill: "bg-participant-2", line: "border-participant-2", css: "var(--color-participant-2)" },
  { fill: "bg-participant-3", line: "border-participant-3", css: "var(--color-participant-3)" },
  { fill: "bg-participant-4", line: "border-participant-4", css: "var(--color-participant-4)" },
  { fill: "bg-participant-5", line: "border-participant-5", css: "var(--color-participant-5)" },
  { fill: "bg-participant-6", line: "border-participant-6", css: "var(--color-participant-6)" },
  { fill: "bg-participant-7", line: "border-participant-7", css: "var(--color-participant-7)" },
  { fill: "bg-participant-8", line: "border-participant-8", css: "var(--color-participant-8)" },
  { fill: "bg-participant-9", line: "border-participant-9", css: "var(--color-participant-9)" },
  { fill: "bg-participant-10", line: "border-participant-10", css: "var(--color-participant-10)" },
] as const;

export type ParticipantColor = (typeof COLORS)[number];

export interface Person extends GroupParticipantResponse {
  color: ParticipantColor;
  initials: string;
  isMe: boolean;
  items: GroupItemResponse[];
  /** What this person ordered for themselves, and their part of the shared dishes. */
  own: number;
  share: number;
}

export function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/);
  const ends = words.length > 1 ? [words[0], words.at(-1)] : [words[0]];
  // By character and not by code unit, or a name in some scripts would be cut in half.
  return ends
    .map((word) => [...(word ?? "")][0] ?? "")
    .join("")
    .toLocaleUpperCase();
}

/** Splits the price of shared dishes like the API does. The first to join pay what is left over. */
export function splitShared(total: number, people: number): number[] {
  const each = Math.floor(total / people);
  return Array.from({ length: people }, (_, i) => each + (i < total % people ? 1 : 0));
}

/** Everyone in the group, in the order they joined, which also gives each their own color. */
export function peopleIn(group: GroupResponse): Person[] {
  const shares = splitShared(group.shared_total_paise, group.participants.length);
  return group.participants.map((one, i) => ({
    ...one,
    color: COLORS[i % COLORS.length] ?? COLORS[0],
    initials: initialsOf(one.name),
    isMe: one.id === group.my_participant_id,
    items: group.items.filter((item) => item.participant_id === one.id && !item.is_shared),
    own: group.totals_by_participant_paise[one.id] ?? 0,
    share: shares[i] ?? 0,
  }));
}

const BLOCKS = new Set(["GUARDRAIL_DIET", "GUARDRAIL_ALLERGEN"]);
const text = (value: unknown) => (typeof value === "string" ? value : null);

/** Why a dish was refused, and for whom. Null if the error is about something else. */
export function blockReason(
  error: (Error & { code?: unknown; details?: Record<string, unknown> }) | null,
  me: string,
): string | null {
  if (!error?.details || !BLOCKS.has(String(error.code))) return null;
  const { participant_id: id, participant_name, allergens, diet, reason } = error.details;
  const name = text(participant_name);
  if (!name || id === me) return error.message;
  if (reason === "private") return t.group.blockPrivate(name);
  const found = Array.isArray(allergens) ? allergens.filter((one) => one in t.allergens) : [];
  if (found.length) {
    const names = found.map((one) => t.allergens[one as keyof typeof t.allergens].toLowerCase());
    return t.group.blockAllergens(name, names.join(", "));
  }
  const known = text(diet);
  return known && known in t.diets
    ? t.group.blockDiet(name, t.diets[known as keyof typeof t.diets].name)
    : error.message;
}

// The API tells the link only once. It opens the group for anyone, so it stays in this tab.
const linkKey = (id: string) => `genie:group-link:${id}`;
export const keepLink = (id: string, url: string) => sessionStorage.setItem(linkKey(id), url);
export const keptLink = (id: string) => sessionStorage.getItem(linkKey(id));
export const dropLink = (id: string) => sessionStorage.removeItem(linkKey(id));

const RETURN = "genie:return-to";

/** Remembers an invitation while its visitor signs in. */
export const comeBackTo = (path: string) => sessionStorage.setItem(RETURN, path);

/** Where to go after signing in. Only ever an invitation on this site. */
export function takeReturnPath(): string | null {
  const path = sessionStorage.getItem(RETURN);
  sessionStorage.removeItem(RETURN);
  return path && /^\/join\/[\w-]+$/.test(path) ? path : null;
}
