import { TICK_MS, VoiceActivity } from "./activity.ts";

export class MicError extends Error {
  readonly denied: boolean;

  constructor(denied: boolean) {
    super(denied ? "denied" : "no microphone");
    this.denied = denied;
  }
}

type Watcher = (talking: boolean) => void;

/** The microphone, for as long as voice mode is open. Nothing here is recorded. */
export class Mic {
  readonly stream: MediaStream;
  level = 0;
  /** Whether someone is talking right now. Never true without a meter. */
  talking = false;
  /** As `talking`, but false as soon as they pause. */
  loud = false;
  private readonly context: AudioContext | null;
  private readonly timer: ReturnType<typeof setInterval> | undefined;
  private readonly watchers = new Set<Watcher>();

  private constructor(stream: MediaStream, metered: boolean) {
    this.stream = stream;
    if (!metered) {
      this.context = null;
      return;
    }
    this.context = new AudioContext();
    void this.context.resume();
    const analyser = new AnalyserNode(this.context, { fftSize: 1024 });
    this.context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const activity = new VoiceActivity();
    this.timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      this.level = Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
      this.talking = activity.hear(this.level);
      this.loud = activity.loud;
      for (const watcher of this.watchers) watcher(this.talking);
    }, TICK_MS);
  }

  /**
   * Asks for the microphone, which the browser shows to the user.
   *
   * Android gives it to one listener at a time, so there the browser's own speech recognition gets
   * it alone (`metered` is false), and a voice can only be told from its words.
   */
  static async open(metered: boolean): Promise<Mic> {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (error) {
      throw new MicError(error instanceof DOMException && error.name === "NotAllowedError");
    }
    if (!metered) for (const track of stream.getTracks()) track.stop();
    return new Mic(stream, metered);
  }

  get metered(): boolean {
    return this.context !== null;
  }

  watch(watcher: Watcher): () => void {
    this.watchers.add(watcher);
    return () => this.watchers.delete(watcher);
  }

  mute(muted: boolean) {
    for (const track of this.stream.getTracks()) track.enabled = !muted;
  }

  close() {
    clearInterval(this.timer);
    this.watchers.clear();
    for (const track of this.stream.getTracks()) track.stop();
    void this.context?.close();
  }
}
