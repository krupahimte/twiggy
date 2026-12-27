import type { Page } from "@playwright/test";
import { expect } from "./fixtures";

/** Stands in for the parts of a browser that need a person, a microphone or a loudspeaker. */
interface FakeVoice {
  /** What the page has said, sentence by sentence. */
  spoken: string[];
  /** Each sentence takes this long. */
  sentenceMs: number;
  /** When the page was last told to be quiet. */
  cutAt: number;
  /** Speech recognition as if someone had said this. */
  say: (text: string, confidence?: number) => void;
  partial: (text: string) => void;
  fail: (error: string) => void;
  /** Makes a real sound in the fake microphone. Returns the time. */
  sound: (volume: number) => number;
  live: () => boolean;
}

declare global {
  interface Window {
    voice: FakeVoice;
  }
}

export interface Fakes {
  recognition?: boolean;
  microphone?: "ready" | "denied" | "missing";
}

export async function fakeVoice(page: Page, fakes: Fakes = {}) {
  await page.addInitScript(({ recognition = true, microphone = "ready" }: Fakes) => {
    const set = (name: string, value: unknown) =>
      Object.defineProperty(window, name, { value, configurable: true, writable: true });

    // biome-ignore lint/suspicious/noExplicitAny: a stand-in for something without a type.
    let ear: any = null;
    const result = (text: string, confidence: number, isFinal: boolean) =>
      Object.assign([{ transcript: text, confidence }], { isFinal });
    const hear = (text: string, confidence: number, isFinal: boolean) =>
      ear?.onresult?.({ resultIndex: 0, results: [result(text, confidence, isFinal)] });
    class Recognition extends EventTarget {
      onend: (() => void) | null = null;
      start() {
        ear = this;
      }
      abort() {
        if (ear === this) ear = null;
        setTimeout(() => this.onend?.(), 5);
      }
    }
    set("SpeechRecognition", undefined);
    set("webkitSpeechRecognition", recognition ? Recognition : undefined);

    let speaking: { timer: ReturnType<typeof setTimeout>; one: { onerror?: () => void } } | null;
    speaking = null;
    set(
      "SpeechSynthesisUtterance",
      class {
        constructor(readonly text: string) {}
      },
    );
    set("speechSynthesis", {
      getVoices: () => [{ name: "Test Heera", lang: "en-IN" }],
      speak: (one: { text: string; onend?: () => void; onerror?: () => void }) => {
        window.voice.spoken.push(one.text);
        const timer = setTimeout(() => {
          speaking = null;
          one.onend?.();
        }, window.voice.sentenceMs);
        speaking = { timer, one };
      },
      cancel: () => {
        window.voice.cutAt = performance.now();
        if (!speaking) return;
        const { timer, one } = speaking;
        speaking = null;
        clearTimeout(timer);
        one.onerror?.();
      },
    });

    let volume: GainNode | null = null;
    let stream: MediaStream | null = null;
    navigator.mediaDevices.getUserMedia = async () => {
      if (microphone === "denied") throw new DOMException("no", "NotAllowedError");
      if (microphone === "missing") throw new DOMException("no", "NotFoundError");
      const context = new AudioContext();
      volume = new GainNode(context, { gain: 0 });
      const tone = new OscillatorNode(context, { frequency: 220 });
      const out = new MediaStreamAudioDestinationNode(context);
      tone.connect(volume).connect(out);
      tone.start();
      stream = out.stream;
      return stream;
    };
    window.voice = {
      spoken: [],
      sentenceMs: 30,
      cutAt: 0,
      say: (text, confidence = 0.9) => {
        hear(text.slice(0, 4), 0, false);
        hear(text, confidence, true);
      },
      partial: (text) => hear(text, 0, false),
      fail: (error) => ear?.onerror?.({ error }),
      sound: (level) => {
        if (volume) volume.gain.value = level;
        return performance.now();
      },
      live: () => stream?.getTracks().some(({ readyState }) => readyState === "live") ?? false,
    };
  }, fakes);
}

export const overlay = (page: Page) => page.getByRole("dialog", { name: "Voice" });
export const label = (page: Page, text: string) => overlay(page).getByText(text, { exact: true });

export async function openVoice(page: Page) {
  await page.getByRole("button", { name: "Talk to Genie" }).click();
  // Other tests may be starting at once on a slow machine.
  await expect(label(page, "Listening")).toBeVisible({ timeout: 20_000 });
}

/** Says it as soon as Genie listens, and waits until Genie has said `answer`. */
export async function speak(page: Page, text: string, answer: RegExp) {
  await expect(label(page, "Listening").or(label(page, "Didn't catch that"))).toBeVisible({
    timeout: 20_000,
  });
  const before = await page.evaluate((said) => {
    const { length } = window.voice.spoken;
    window.voice.say(said);
    return length;
  }, text);
  await expect
    .poll(() => page.evaluate((n) => window.voice.spoken.slice(n).join(" "), before), {
      message: `the answer to "${text}"`,
      timeout: 20_000,
    })
    .toMatch(answer);
}
