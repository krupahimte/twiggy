import { api } from "../api-client/client";
import { TICK_MS } from "./activity";
import type { Mic } from "./mic";

/** Turns speech into text. */
export interface Ears {
  onPartial: (text: string) => void;
  onFinal: (text: string, confidence: number) => void;
  /** They can't go on. `denied` if the user has forbidden it. */
  onLost: (denied: boolean) => void;
  start: () => void;
  /** Forgets everything heard so far and begins again. */
  restart: () => void;
  stop: () => void;
}

// Not in TypeScript's own list of browser features yet.
interface Recognition extends EventTarget {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  abort: () => void;
  onresult: ((event: { resultIndex: number; results: SpeechRecognitionResultList }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
}

function recognition(): (new () => Recognition) | undefined {
  const names = window as unknown as Record<string, new () => Recognition>;
  return names.SpeechRecognition ?? names.webkitSpeechRecognition;
}

export const browserHears = () => recognition() !== undefined;
export const browserRecords = () => typeof MediaRecorder !== "undefined";

const nothing = () => {};
const HARMLESS = new Set(["no-speech", "aborted"]);
const DENIED = "not-allowed";

/** The browser's own speech recognition. */
export class BrowserEars implements Ears {
  onPartial: Ears["onPartial"] = nothing;
  onFinal: Ears["onFinal"] = nothing;
  onLost: Ears["onLost"] = nothing;
  private on = false;
  private current: Recognition | null = null;

  start() {
    this.on = true;
    if (!this.current) this.begin();
  }

  restart() {
    this.on = true;
    if (!this.current) return this.begin();
    // Begins again when the browser says that this one is over.
    this.current.onresult = null;
    this.current.abort();
  }

  stop() {
    this.on = false;
    if (!this.current) return;
    this.current.onresult = null;
    this.current.abort();
  }

  private begin() {
    const Kind = recognition();
    if (!Kind) return this.onLost(false);
    const ear = new Kind();
    this.current = ear;
    ear.lang = "en-IN";
    ear.continuous = true;
    ear.interimResults = true;
    ear.onresult = ({ resultIndex, results }) => {
      let partial = "";
      for (const result of Array.from(results).slice(resultIndex)) {
        const best = result[0];
        if (!best) continue;
        if (result.isFinal) this.onFinal(best.transcript.trim(), best.confidence);
        else partial += best.transcript;
      }
      if (partial.trim()) this.onPartial(partial.trim());
    };
    ear.onerror = ({ error }) => {
      if (HARMLESS.has(error)) return;
      this.on = false;
      this.onLost(error === DENIED);
    };
    // Browsers stop by themselves after a while of silence.
    ear.onend = () => {
      this.current = null;
      if (this.on) this.begin();
    };
    ear.start();
  }
}

const LONGEST_MS = 15_000;
/** Silence is thrown away in pieces of this length, and never leaves the browser. */
const EMPTY_MS = 8_000;

/** For browsers without it: records one utterance at a time and lets the API turn it into text. */
export class RecorderEars implements Ears {
  onPartial: Ears["onPartial"] = nothing;
  onFinal: Ears["onFinal"] = nothing;
  onLost: Ears["onLost"] = nothing;
  private readonly mic: Mic;
  private recorder: MediaRecorder | null = null;
  private ticks = 0;
  private spoke = false;
  /** Goes up when everything heard so far no longer counts. */
  private round = 0;

  constructor(mic: Mic) {
    this.mic = mic;
    mic.watch((talking) => this.tick(talking));
  }

  start() {
    if (!this.recorder) this.record();
  }

  restart() {
    this.stop();
    this.record();
  }

  stop() {
    this.round += 1;
    this.cut(false);
  }

  private tick(talking: boolean) {
    if (!this.recorder) return;
    this.ticks += 1;
    if (talking && !this.spoke) {
      this.spoke = true;
      this.ticks = 0;
    }
    if (talking) this.onPartial("");
    const ms = this.ticks * TICK_MS;
    if (this.spoke ? !talking || ms > LONGEST_MS : ms > EMPTY_MS) {
      this.cut(this.spoke);
      this.record();
    }
  }

  private record() {
    this.ticks = 0;
    this.spoke = false;
    const type = ["audio/webm", "audio/mp4", "audio/ogg"].find(MediaRecorder.isTypeSupported);
    this.recorder = new MediaRecorder(this.mic.stream, {
      mimeType: type,
      audioBitsPerSecond: 32_000,
    });
    this.recorder.start();
  }

  private cut(send: boolean) {
    const recorder = this.recorder;
    this.recorder = null;
    if (!recorder) return;
    if (send) {
      const { round } = this;
      recorder.addEventListener("dataavailable", ({ data }) => void this.send(data, round));
    }
    recorder.stop();
  }

  private async send(sound: Blob, round: number) {
    try {
      const { transcript } = await api.transcribe(sound);
      // The API leaves out what the model itself is unsure of.
      if (round === this.round) this.onFinal(transcript, 1);
    } catch {
      if (round === this.round) this.onLost(false);
    }
  }
}
