import { isYes } from "../agent/confirm.ts";

// The API decides, by the same rule. This only saves the user a round trip for everything else.
const POLITE = new Set(["please", "ok", "okay", "ji", "genie"]);
/** Below this, a browser is only guessing. It gives 0 if it doesn't say. */
const UNSURE = 0.4;
const SURE = 0.6;

export const wordsOf = (text: string): string[] =>
  text
    .normalize("NFKC")
    .toLowerCase()
    .match(/[\p{L}\p{N}\p{M}]+/gu) ?? [];

const core = (text: string) =>
  wordsOf(text)
    .filter((word) => !POLITE.has(word))
    .join(" ");

/** Whether someone said one of the phrases and nothing else, except for a polite word. */
export function agrees(transcript: string, phrases: string[]): boolean {
  const said = core(transcript);
  return said !== "" && phrases.some((phrase) => core(phrase) === said);
}

/** Whether the microphone only heard what the page was saying. */
export const isEcho = (heard: string, spoken: string): boolean =>
  ` ${wordsOf(spoken).join(" ")} `.includes(` ${wordsOf(heard).join(" ")} `);

export interface Utterance {
  text: string;
  confidence: number;
  /** What the page was saying while this was said, or null if it was silent all the time. */
  over: string | null;
}

export type Decision = "ignore" | "repeat" | "confirm" | "edit" | "send";

/** What to do about something that was heard. `asking` means that a preview waits for a yes. */
export function decide(heard: Utterance, asking: boolean, phrases: string[]): Decision {
  const { text, confidence, over } = heard;
  if (wordsOf(text).length === 0) return "ignore";
  if (over !== null && isEcho(text, over)) return "ignore";
  if (asking) {
    if (agrees(text, phrases)) {
      // Said into our own voice, it may be our own voice.
      return over !== null || (confidence > 0 && confidence < SURE) ? "repeat" : "confirm";
    }
    // Typed, these would order too. Spoken, only the phrases on the screen do.
    if (isYes(text)) return "repeat";
    if (["edit", "edit it", "change", "change it"].includes(core(text))) return "edit";
  }
  return confidence > 0 && confidence < UNSURE ? "repeat" : "send";
}
