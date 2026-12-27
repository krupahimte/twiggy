"use client";

import * as Dialog from "@radix-ui/react-dialog";
import type { OrderPreviewResponse, OrderStatus, VoiceChoice } from "@twiggy/schemas";
import { type RefObject, useEffect, useRef, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Icon, type IconName } from "@/components/primitives/Icon";
import { ErrorNotice } from "@/components/primitives/Notice";
import {
  type GenieMessage,
  type Placed,
  placedIn,
  previewOf,
  toolParts,
} from "@/lib/agent/messages";
import { api } from "@/lib/api-client/client";
import { ApiError, mayHaveOrdered } from "@/lib/api-client/errors";
import { rupees } from "@/lib/format";
import { usePlaceOrder } from "@/lib/queries";
import { t } from "@/lib/strings";
import type { Phase } from "@/lib/voice/engine";
import type { Mic } from "@/lib/voice/mic";
import { decide, type Utterance } from "@/lib/voice/phrases";
import { sayReply } from "@/lib/voice/script";
import { chime } from "@/lib/voice/speaker";
import { useVoice } from "@/lib/voice/useVoice";

export interface VoiceOverlayProps {
  choice: VoiceChoice;
  messages: GenieMessage[];
  busy: boolean;
  /** Why the last message got no answer. */
  error: string | null;
  /** An order that is being placed can't be called back. */
  canStop: boolean;
  /** Of the order that is on its way. */
  status?: OrderStatus;
  /** Gets the focus when this closes. */
  returnTo: RefObject<HTMLElement | null>;
  onSay: (text: string, voiceId: string) => void;
  onStop: () => void;
  onPlaced: (messageId: string, placed: Placed) => void;
  onClose: (notice?: string) => void;
}

/** The preview that waits for a yes, if Genie's last answer was one. */
function waiting(messages: GenieMessage[]): OrderPreviewResponse | null {
  const last = messages.at(-1);
  if (last?.role !== "assistant") return null;
  const part = toolParts(last).at(-1);
  const preview = part ? previewOf(part) : null;
  const done = placedIn(messages).some((one) => one.confirmation_id === preview?.confirmation_id);
  return done ? null : preview;
}

/** Voice mode: the same chat, spoken. It lies over the chat, which goes on underneath. */
export function VoiceOverlay(props: VoiceOverlayProps) {
  const { messages, busy, error, canStop, status, onSay, onPlaced } = props;
  const place = usePlaceOrder();
  const content = useRef<HTMLDivElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);
  // The user wanted to change the order in this message, or it can't be placed any more. An
  // unchanged cart keeps its confirmation, so a new preview may well have the same one.
  const [dropped, setDropped] = useState<string | null>(null);
  // A large order needs two yeses. This one has had its first.
  const agreedOnce = useRef<string | null>(null);

  const preview = busy ? null : waiting(messages);
  const latest = messages.at(-1)?.id ?? null;
  const asking = latest !== dropped ? preview : null;

  const { room, state, close } = useVoice(
    props.choice,
    (heard) => onUtterance(heard),
    props.onClose,
  );
  const engine = room?.engine;

  const missed = () => {
    engine?.listen(true);
    void chime();
  };
  const onUtterance = (heard: Utterance) => {
    if (!room) return;
    setProblem(null);
    switch (decide(heard, asking !== null, room.phrases)) {
      case "ignore":
        return;
      case "repeat":
        return missed();
      case "confirm":
        return void (asking && confirm(asking, heard.text));
      case "edit":
        setDropped(latest);
        agreedOnce.current = null;
        return void room.engine.speak(t.voice.whatChange);
      case "send":
        return onSay(heard.text, room.id);
    }
  };

  /** The server decides whether that was a yes. Only then is anything ordered. */
  const confirm = async (order: OrderPreviewResponse, words: string) => {
    const { confirmation_id: id, requires_budget_confirm: large } = order;
    let sent = false;
    engine?.think();
    setPlacing(true);
    try {
      const { accepted } = await api.confirmVoice(words, id);
      if (!accepted) return missed();
      if (large && agreedOnce.current !== id) {
        agreedOnce.current = id;
        const [total, cap] = [rupees(order.total_paise), rupees(order.budget_cap_paise)];
        return void engine?.speak(t.voice.large(total, cap));
      }
      sent = true;
      const placed = await place.mutateAsync({ confirmation_id: id, budget_confirmed: large });
      onPlaced(latest ?? "", { confirmation_id: id, order_id: placed.id });
      void engine?.speak(t.voice.placed);
    } catch (reason) {
      const answered = reason instanceof ApiError && !reason.unreachable;
      // Whatever is wrong with the preview itself, another yes won't mend it.
      const useless = answered && reason.code?.startsWith("CONFIRMATION_");
      // An unused preview can't have ordered anything, unless the server says it was used.
      const unclear = (sent || useless) && mayHaveOrdered(reason);
      const why = reason instanceof Error ? reason.message : t.errors.unexpected;
      const text = unclear
        ? `${t.order.unknownTitle}. ${t.order.unknownHint}`
        : `${t.order.failedTitle}. ${why}`;
      setProblem(text);
      // After a lost connection, the same yes may be given again. It can't order twice.
      if (useless || (sent && answered)) setDropped(latest);
      void engine?.speak(text);
    } finally {
      setPlacing(false);
    }
  };

  // Genie thinks while a message is on its way, and then says the answer.
  const inTurn = useRef(false);
  const stopped = useRef(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the end of a turn matters, not each word.
  useEffect(() => {
    if (!room) return;
    if (busy) {
      inTurn.current = true;
      room.engine.think();
      return;
    }
    if (!inTurn.current) return;
    inTurn.current = false;
    const last = messages.at(-1);
    const reply = last?.role === "assistant" ? sayReply(last, room.phrases) : "";
    const text = stopped.current ? "" : (error ?? reply);
    stopped.current = false;
    if (error) setProblem(error);
    if (text) void room.engine.speak(text);
    else room.engine.listen();
  }, [room, busy, error]);

  // News about the order, unless someone is in the middle of something.
  const known = useRef(status);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only news about the order is worth saying.
  useEffect(() => {
    const before = known.current;
    known.current = status;
    if (!room || !status || !before || before === status || asking) return;
    const free = room.engine.state.phase === "listening" && !room.mic.talking;
    if (free && document.visibilityState === "visible") {
      void room.engine.speak(`${t.order.status[status]}.`);
    }
  }, [status]);

  const phase = state?.phase ?? null;
  const muted = state?.muted ?? false;
  const canPause = phase === "speaking" || (phase === "thinking" && canStop && !placing);
  const toggleMic = () => {
    if (!room) return;
    room.mic.mute(!muted);
    room.engine.mute(!muted);
  };
  const stop = () => {
    if (!canPause) return;
    if (phase === "speaking") return engine?.listen();
    stopped.current = true;
    props.onStop();
  };
  const label = !phase ? t.voice.opening : state?.missed ? t.voice.missed : t.voice.phase[phase];

  return (
    <Dialog.Root open onOpenChange={(open) => !open && close("user_exit")}>
      <Dialog.Portal>
        <Dialog.Content
          ref={content}
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => {
            // The space bar then works at once, and no button looks chosen.
            event.preventDefault();
            content.current?.focus();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            props.returnTo.current?.focus();
          }}
          onKeyDown={(event) => {
            if (event.key !== " " || event.target !== event.currentTarget) return;
            event.preventDefault();
            toggleMic();
          }}
          className="enter-fade fixed inset-0 z-(--z-modal) flex flex-col overflow-y-auto bg-bg"
        >
          <header className="flex h-14 shrink-0 items-center justify-between gap-4 px-4 lg:px-6">
            <Dialog.Title className="text-h3 text-strong">{t.voice.title}</Dialog.Title>
            {phase && (
              <p className="flex items-center gap-2 text-small font-medium">
                <span
                  aria-hidden="true"
                  className={`size-2.5 rounded-full ${muted ? "border border-strong" : "bg-danger"}`}
                />
                <span aria-hidden="true">{muted ? t.voice.micOff : t.voice.micOn}</span>
                <span role="status" className="sr-only">
                  {muted ? t.voice.micOffLabel : t.voice.micOnLabel}
                </span>
              </p>
            )}
          </header>

          <div className="mx-auto flex w-full max-w-[560px] flex-1 flex-col items-center justify-center gap-8 px-4 py-6">
            <p aria-live="assertive" className="text-h2 text-strong">
              {label}
            </p>
            <Circle phase={phase} mic={muted ? null : (room?.mic ?? null)} muted={muted} />
            {asking && room && <Asking preview={asking} phrases={room.phrases} />}
            {problem && <ErrorNotice>{problem}</ErrorNotice>}
            {/* The newest words stay in view, and the oldest fade out above them. */}
            <div className="flex h-[3.2rem] w-full max-w-[440px] flex-col justify-end overflow-hidden text-center text-[1.125rem] leading-[1.4] font-medium [mask-image:linear-gradient(transparent,black_35%)]">
              <p aria-live="polite" className={state?.heard ? "text-default" : "text-muted"}>
                {state?.heard || (phase && !messages.length ? t.voice.firstRun : "")}
              </p>
            </div>
            {state?.missed && <p className="text-muted">{t.voice.sayAgain}</p>}
            {room?.silent && (
              <p className="text-small text-muted">
                <span className="font-medium">{t.voice.noSpeech}.</span> {t.voice.noSpeechHint}
              </p>
            )}
          </div>

          <div className="mx-auto grid w-full max-w-[560px] shrink-0 grid-cols-3 gap-2 p-4 pb-6 sm:gap-3">
            <Control
              icon={muted ? "micOff" : "mic"}
              text={muted ? t.voice.unmute : t.voice.mute}
              onClick={toggleMic}
              off={!phase}
            />
            <Control icon="stop" text={t.voice.stop} onClick={stop} off={!canPause} />
            <Control
              icon="keyboard"
              text={t.voice.toText}
              onClick={() => close("switched_to_text")}
            />
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Control({
  icon,
  text,
  onClick,
  off = false,
}: {
  icon: IconName;
  text: string;
  onClick: () => void;
  off?: boolean;
}) {
  return (
    <Button
      aria-disabled={off || undefined}
      onClick={() => !off && onClick()}
      className="h-14! px-1! text-small sm:text-body [&>span]:flex-col [&>span]:gap-1 sm:[&>span]:flex-row sm:[&>span]:gap-2"
    >
      <Icon name={icon} className="size-5" />
      {text}
    </Button>
  );
}

/** The order once more, large enough to check while Genie reads it out. */
function Asking({ preview, phrases }: { preview: OrderPreviewResponse; phrases: string[] }) {
  return (
    <section
      aria-live="assertive"
      aria-label={t.voice.confirmTitle}
      className="enter-up grid w-full gap-3 rounded-lg border-2 border-(--color-primary) bg-surface-1 p-4"
    >
      <h2 className="text-h2 text-strong">{t.voice.confirmTitle}</h2>
      <ul className="grid gap-1">
        {preview.items.map((item) => (
          <li key={item.id} className="flex items-baseline justify-between gap-3">
            <span className="min-w-0 break-words">
              {t.order.times(item.quantity)} {item.dish_name}
            </span>
            <span className="tabular-nums">{rupees(item.price_paise * item.quantity)}</span>
          </li>
        ))}
      </ul>
      <p className="flex items-baseline justify-between text-h3 text-strong">
        <span>{t.order.total}</span>
        <span className="tabular-nums">{rupees(preview.total_paise)}</span>
      </p>
      <p>{t.voice.confirmHow(phrases)}</p>
    </section>
  );
}

const LOOKS: Record<Phase, string> = {
  listening: "bg-primary-fill",
  thinking: "animate-[pulse_1.6s_ease-in-out_infinite] bg-surface-2",
  speaking: "breathe bg-primary",
};
const LOUD = 0.12;

/** Grows with the user's voice. Where that can't be measured, it breathes by itself. */
function Circle({ phase, mic, muted }: { phase: Phase | null; mic: Mic | null; muted: boolean }) {
  const circle = useRef<HTMLDivElement>(null);
  const follows = phase === "listening" && Boolean(mic?.metered);
  useEffect(() => {
    if (!follows || !mic || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const node = circle.current;
    let shown = 0;
    let frame = 0;
    const draw = () => {
      shown += (Math.min(mic.level / LOUD, 1) - shown) * 0.2;
      if (node) node.style.scale = String(1 + shown * 0.35);
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => {
      cancelAnimationFrame(frame);
      if (node) node.style.scale = "";
    };
  }, [follows, mic]);
  const look = !phase || muted ? "bg-surface-2" : LOOKS[phase];
  return (
    <div
      ref={circle}
      aria-hidden="true"
      className={`my-4 size-[120px] shrink-0 rounded-full transition-colors duration-(--duration-slow) ${look} ${phase === "listening" && !follows && !muted ? "breathe" : ""} ${phase ? "calm-pulse" : ""}`}
    />
  );
}
