"use client";

import { type KeyboardEvent, type RefObject, useEffect, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { t } from "@/lib/strings";

const MAX_LENGTH = 2000;

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));

export function Composer({
  inputRef,
  onSend,
  onStop,
  busy,
  canStop,
  disabled = false,
  last,
  placeholder,
}: {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  onSend: (text: string) => void;
  onStop: () => void;
  busy: boolean;
  /** An order that is being placed can't be called back. */
  canStop: boolean;
  disabled?: boolean;
  /** What the user wrote last, for the up arrow. */
  last?: string;
  placeholder: string;
}) {
  const [text, setText] = useState("");

  useEffect(() => {
    const focus = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      if (isTyping(event.target) || document.querySelector("[role=dialog]")) return;
      event.preventDefault();
      inputRef.current?.focus();
    };
    document.addEventListener("keydown", focus);
    return () => document.removeEventListener("keydown", focus);
  }, [inputRef]);

  const send = () => {
    const message = text.trim();
    if (!message || busy) return;
    setText("");
    onSend(message);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    // Enter also picks a word while typing Hindi, for example.
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    } else if (event.key === "Escape") {
      setText("");
    } else if (event.key === "ArrowUp" && text === "" && last) {
      event.preventDefault();
      setText(last);
    }
  };
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      <textarea
        ref={inputRef}
        rows={1}
        value={text}
        disabled={disabled}
        maxLength={MAX_LENGTH}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        aria-label={t.chat.composer}
        placeholder={placeholder}
        enterKeyHint="send"
        className="field field-sizing-content max-h-40 min-h-11 flex-1 resize-none py-2.5"
      />
      {busy ? (
        <Button size="lg" disabled={!canStop} onClick={onStop}>
          {t.chat.stop}
        </Button>
      ) : (
        <Button type="submit" variant="primary" size="lg" disabled={disabled}>
          {t.chat.send}
        </Button>
      )}
    </form>
  );
}
