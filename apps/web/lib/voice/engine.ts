import { isEcho, type Utterance } from "./phrases.ts";

export type Phase = "listening" | "thinking" | "speaking";

export interface VoiceState {
  phase: Phase;
  /** The words as they come in. */
  heard: string;
  missed: boolean;
  muted: boolean;
}

interface EarParts {
  start: () => void;
  restart: () => void;
  stop: () => void;
}

interface Parts {
  ears: EarParts;
  speaker: { say: (text: string) => Promise<void>; stop: () => void };
  silenceMs: number;
  onUtterance: (heard: Utterance) => void;
  onSilence: () => void;
  onChange: (state: VoiceState) => void;
}

/**
 * Whose turn it is: the user's, Genie's to think, or Genie's to speak.
 *
 * While the page speaks, the microphone stays open so that the user can cut in. Whatever is said
 * over the page's own voice is marked, because it may be that voice.
 */
export class VoiceEngine {
  state: VoiceState = { phase: "listening", heard: "", missed: false, muted: false };
  private ears: EarParts;
  private readonly parts: Parts;
  private over: string | null = null;
  private turn = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private closed = false;

  constructor(parts: Parts) {
    this.parts = parts;
    this.ears = parts.ears;
  }

  listen(missed = false) {
    if (this.closed) return;
    this.turn += 1;
    this.over = null;
    this.parts.speaker.stop();
    this.change({ phase: "listening", missed });
    // From the beginning, or the end of what the page said would count as the user's words.
    if (!this.state.muted) this.ears.restart();
    this.wait();
  }

  think() {
    if (this.closed) return;
    this.turn += 1;
    clearTimeout(this.timer);
    this.parts.speaker.stop();
    this.ears.stop();
    this.change({ phase: "thinking", missed: false });
  }

  async speak(text: string): Promise<void> {
    if (this.closed) return;
    this.turn += 1;
    const { turn } = this;
    clearTimeout(this.timer);
    this.over = text;
    this.change({ phase: "speaking", missed: false });
    if (!this.state.muted) this.ears.start();
    await this.parts.speaker.say(text);
    if (turn === this.turn) this.listen();
  }

  /** For when the browser's own speech recognition gives up. */
  changeEars(ears: EarParts) {
    this.ears = ears;
    if (!this.closed && !this.state.muted && this.state.phase !== "thinking") ears.start();
  }

  mute(muted: boolean) {
    this.change({ muted });
    if (muted) this.ears.stop();
    else if (this.state.phase !== "thinking") this.ears.start();
  }

  /** Someone is talking. If the page is too, it falls silent. */
  onVoice() {
    if (this.state.muted || this.closed) return;
    if (this.state.phase === "speaking") this.cutIn();
    else if (this.state.phase === "listening") this.wait();
  }

  onPartial(text: string) {
    if (!this.hears(text)) return;
    this.change({ heard: text || this.state.heard, missed: false });
    this.wait();
  }

  onFinal(text: string, confidence: number) {
    if (!this.hears(text)) return;
    const { over } = this;
    this.over = null;
    this.change({ heard: text, missed: false });
    this.wait();
    this.parts.onUtterance({ text, confidence, over });
  }

  close() {
    this.closed = true;
    this.turn += 1;
    clearTimeout(this.timer);
    this.parts.speaker.stop();
    this.ears.stop();
  }

  /** Whether these words are the user's to say now. */
  private hears(text: string): boolean {
    if (this.closed || this.state.muted || this.state.phase === "thinking") return false;
    if (this.state.phase !== "speaking") return true;
    if (!text || isEcho(text, this.over ?? "")) return false;
    this.cutIn();
    return true;
  }

  private cutIn() {
    this.turn += 1;
    this.parts.speaker.stop();
    this.change({ phase: "listening", heard: "" });
    this.wait();
  }

  private wait() {
    clearTimeout(this.timer);
    this.timer = setTimeout(this.parts.onSilence, this.parts.silenceMs);
  }

  private change(changes: Partial<VoiceState>) {
    this.state = { ...this.state, ...changes };
    this.parts.onChange(this.state);
  }
}
