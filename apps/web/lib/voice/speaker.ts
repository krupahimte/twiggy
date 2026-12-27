import type { VoiceChoice } from "@twiggy/schemas";

const FEMALE = /\b(female|zira|heera|neerja|samantha|veena|aria|jenny|kalpana|sonia|libby)\b/i;
const MALE = /\b(male|ravi|david|mark|prabhat|rishi|hemant|guy|daniel|ryan)\b/i;
const LIST_MS = 600;
const SLOWEST_START_MS = 3_000;
const SLOWEST_LETTER_MS = 150;

/** Picks an Indian voice if there is one, then any English one. Names are all we have to go by. */
export function pickVoice<V extends { name: string; lang: string }>(
  voices: V[],
  choice: VoiceChoice,
): V | undefined {
  const english = voices.filter(({ lang }) => /^en\b/i.test(lang));
  const wanted = choice === "female" ? FEMALE : choice === "male" ? MALE : /./;
  const indian = (voice: V) => /^en[-_]IN/i.test(voice.lang);
  const fitting = english.filter(({ name }) => wanted.test(name));
  return fitting.find(indian) ?? fitting[0] ?? english.find(indian) ?? english[0];
}

/** Long texts are cut into sentences, because some browsers fall silent in the middle. */
export const sentencesOf = (text: string): string[] =>
  text
    .split(/(?<=[.!?])\s+|\n+/)
    .map((one) => one.trim())
    .filter(Boolean);

export class Speaker {
  private readonly voice: SpeechSynthesisVoice | undefined;
  private finish = () => {};

  private constructor(voice: SpeechSynthesisVoice | undefined) {
    this.voice = voice;
  }

  static async open(choice: VoiceChoice): Promise<Speaker> {
    if (!("speechSynthesis" in window)) return new Speaker(undefined);
    const synth = window.speechSynthesis;
    if (!synth.getVoices().length) {
      // Some browsers load the list only when it is first asked for.
      await new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, LIST_MS);
        synth.onvoiceschanged = () => {
          clearTimeout(timer);
          resolve();
        };
      });
    }
    return new Speaker(pickVoice(synth.getVoices(), choice));
  }

  /** Without a voice there is only a chime, and the text on the screen. */
  get mute(): boolean {
    return this.voice === undefined;
  }

  /** Resolves when all is said, or when it was stopped. */
  async say(text: string): Promise<void> {
    this.stop();
    if (!this.voice) return chime();
    const synth = window.speechSynthesis;
    let stopped = false;
    const stop = new Promise<void>((resolve) => {
      this.finish = () => {
        stopped = true;
        resolve();
      };
    });
    for (const sentence of sentencesOf(text)) {
      const utterance = new SpeechSynthesisUtterance(sentence);
      utterance.voice = this.voice;
      utterance.lang = this.voice.lang;
      const over = new Promise<void>((resolve) => {
        utterance.onend = () => resolve();
        utterance.onerror = () => resolve();
        // In case the browser never says that it has finished.
        setTimeout(resolve, SLOWEST_START_MS + sentence.length * SLOWEST_LETTER_MS);
      });
      synth.speak(utterance);
      await Promise.race([over, stop]);
      if (stopped) return;
    }
  }

  stop() {
    this.finish();
    if (this.voice) window.speechSynthesis.cancel();
  }
}

/** Two short notes. */
export async function chime(): Promise<void> {
  const context = new AudioContext();
  const volume = new GainNode(context, { gain: 0.08 });
  volume.connect(context.destination);
  [660, 880].forEach((frequency, i) => {
    const note = new OscillatorNode(context, { frequency });
    note.connect(volume);
    note.start(context.currentTime + i * 0.12);
    note.stop(context.currentTime + i * 0.12 + 0.1);
  });
  await new Promise((resolve) => setTimeout(resolve, 300));
  await context.close();
}
