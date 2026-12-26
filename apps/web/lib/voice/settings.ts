const KEY = "genie:voice-silence";
export const SILENCE = { min: 15, max: 120, step: 15, usual: 60 };

/** After how many seconds of silence voice mode ends. A matter of this device, so it stays here. */
export function silenceSeconds(): number {
  const saved = Number(localStorage.getItem(KEY));
  return saved >= SILENCE.min && saved <= SILENCE.max ? saved : SILENCE.usual;
}

export const keepSilenceSeconds = (seconds: number) => localStorage.setItem(KEY, String(seconds));

export const VOICE_OFFERED = process.env.NEXT_PUBLIC_VOICE_ENABLED !== "false";
