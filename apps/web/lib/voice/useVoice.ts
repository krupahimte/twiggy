"use client";

import type { VoiceChoice, VoiceEndReason } from "@twiggy/schemas";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client/client";
import { t } from "@/lib/strings";
import { BrowserEars, browserHears, browserRecords, type Ears, RecorderEars } from "./ears";
import { VoiceEngine, type VoiceState } from "./engine";
import { Mic, MicError } from "./mic";
import type { Utterance } from "./phrases";
import { silenceSeconds } from "./settings";
import { Speaker } from "./speaker";

export interface VoiceRoom {
  /** The voice session, to which spoken messages belong. */
  id: string;
  /** What orders when it is said alone. */
  phrases: string[];
  engine: VoiceEngine;
  mic: Mic;
  /** The browser has no voice. */
  silent: boolean;
}

/** Turns on the microphone while it is mounted. Everything is off again when it goes. */
export function useVoice(
  choice: VoiceChoice,
  onUtterance: (heard: Utterance) => void,
  onClose: (notice?: string) => void,
) {
  const [room, setRoom] = useState<VoiceRoom | null>(null);
  const [state, setState] = useState<VoiceState | null>(null);
  const latest = useRef({ choice, onUtterance, onClose });
  latest.current = { choice, onUtterance, onClose };
  const reason = useRef<VoiceEndReason>("user_exit");

  const close = useCallback((why: VoiceEndReason, notice?: string) => {
    reason.current = why;
    latest.current.onClose(notice);
  }, []);

  useEffect(() => {
    let gone = false;
    const undo: (() => void)[] = [];
    const cleanUp = () => {
      for (const step of undo.splice(0).reverse()) step();
    };

    const open = async () => {
      const native = browserHears();
      if (!navigator.mediaDevices || !(native || browserRecords())) {
        return close("error", t.voice.unsupported);
      }
      const mic = await Mic.open(!native || !/Android/.test(navigator.userAgent));
      undo.push(() => mic.close());
      if (gone) return cleanUp();
      const speaker = await Speaker.open(latest.current.choice);
      const [{ phrases }, { id }] = await Promise.all([
        api.voicePhrases(),
        api.startVoice(
          native ? "web_speech" : "groq_whisper",
          speaker.mute ? "none" : "web_speech",
        ),
      ]);
      undo.push(() => void api.endVoice(id, reason.current).catch(() => {}));
      if (gone) return cleanUp();

      const ears: Ears = native ? new BrowserEars() : new RecorderEars(mic);
      const engine = new VoiceEngine({
        ears,
        speaker,
        silenceMs: silenceSeconds() * 1000,
        onUtterance: (heard) => latest.current.onUtterance(heard),
        onSilence: () => close("timeout", t.voice.timedOut),
        onChange: setState,
      });
      const listenWith = (one: Ears) => {
        one.onPartial = (text) => engine.onPartial(text);
        one.onFinal = (text, confidence) => engine.onFinal(text, confidence);
        one.onLost = (denied) => {
          if (denied) return close("error", t.voice.denied);
          // Some browsers have speech recognition in name only.
          if (one instanceof BrowserEars && browserRecords() && mic.metered) {
            const spare = new RecorderEars(mic);
            listenWith(spare);
            return engine.changeEars(spare);
          }
          close("error", t.voice.broken);
        };
      };
      listenWith(ears);
      // The end of what the user said must not cut off a quick answer to it.
      mic.watch((talking) => talking && mic.loud && engine.onVoice());
      undo.push(() => engine.close());
      setRoom({ id, phrases, engine, mic, silent: speaker.mute });
      engine.listen();
    };
    open().catch((error) => {
      if (gone) return cleanUp();
      const denied = error instanceof MicError && error.denied;
      const noMic = error instanceof MicError && !error.denied;
      close("error", denied ? t.voice.denied : noMic ? t.voice.noMic : t.voice.broken);
    });
    window.addEventListener("pagehide", cleanUp);
    return () => {
      gone = true;
      window.removeEventListener("pagehide", cleanUp);
      cleanUp();
    };
  }, [close]);

  return { room, state, close };
}
