"use client";

import { useChat } from "@ai-sdk/react";
import { useEffect, useRef, useState } from "react";
import { CartSummary, LiveCart } from "@/components/cart/LiveCart";
import { Composer } from "@/components/chat/Composer";
import { Conversation } from "@/components/chat/Conversation";
import { OrderStatusStrip } from "@/components/orders/OrderStatusStrip";
import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { Sheet } from "@/components/primitives/Modal";
import { ErrorNotice } from "@/components/primitives/Notice";
import { answerOf, CART_TOOLS, type Placed, textOf, toolParts } from "@/lib/agent/messages";
import { canRepeat, useGenie } from "@/lib/genie";
import { useActiveOrder, useMe, useReloadCartAndOrder } from "@/lib/queries";
import { t } from "@/lib/strings";
import { UnfinishedProfile } from "../UnfinishedProfile";

const CHANGES = new Set([...CART_TOOLS, "place_order", "cancel_order"]);

export function ChatScreen() {
  const me = useMe();
  const order = useActiveOrder();
  const reload = useReloadCartAndOrder();
  const { chat, startOver } = useGenie();
  const { messages, sendMessage, setMessages, regenerate, stop, status, error } = useChat({ chat });
  const [cart, setCart] = useState(false);
  const [editing, setEditing] = useState(false);
  const composer = useRef<HTMLTextAreaElement>(null);

  const busy = status === "submitted" || status === "streaming";
  const ready = me.data?.profile !== null;
  const parts = messages.flatMap(toolParts);
  const placing = busy && parts.some((p) => p.toolName === "place_order" && !answerOf(p));

  // The cart and the order follow each change that Genie makes, while the reply still runs.
  const changes = parts.filter((part) => CHANGES.has(part.toolName) && answerOf(part)).length;
  useEffect(() => {
    if (changes) reload();
  }, [changes, reload]);

  const say = (text: string) => {
    if (busy) return;
    setEditing(false);
    void sendMessage({ text });
  };
  const again = () => (canRepeat(messages) ? void regenerate() : say(t.chat.goOn));
  const edit = () => {
    setEditing(true);
    composer.current?.focus();
  };
  const onPlaced = (id: string, data: Placed) =>
    setMessages((now) =>
      now.map((message) =>
        message.id === id
          ? { ...message, parts: [...message.parts, { type: "data-placed", data }] }
          : message,
      ),
    );
  const preview = () => {
    setCart(false);
    say(t.chat.askPreview);
  };
  const restart = () => {
    setEditing(false);
    startOver();
    composer.current?.focus();
  };
  const started = messages.length > 0;
  const panel = <LiveCart onPreview={preview} previewOff={busy || !ready} />;

  return (
    <div className="grid h-full lg:grid-cols-[minmax(0,1fr)_320px]">
      <section className="flex min-h-0 min-w-0 flex-col" aria-label={t.nav.chat}>
        <div
          className={`h-14 shrink-0 items-center justify-between gap-2 border-b border-subtle px-4 lg:flex lg:px-6 ${started ? "flex" : "hidden"}`}
        >
          <p className="text-h3 text-strong">{t.chat.title}</p>
          {started && (
            <Button size="sm" disabled={placing} onClick={restart}>
              <Icon name="plus" />
              {t.chat.new}
            </Button>
          )}
        </div>
        <div className="mx-auto flex min-h-0 w-full max-w-[760px] flex-1 flex-col">
          {!ready ? (
            <UnfinishedProfile />
          ) : started ? (
            <Conversation
              messages={messages}
              busy={busy}
              onSay={say}
              onEdit={edit}
              onPlaced={onPlaced}
            >
              {error && (
                <div className="pb-6">
                  <ErrorNotice
                    action={
                      <Button size="sm" onClick={again}>
                        {t.retry}
                      </Button>
                    }
                  >
                    {error.message || t.chat.failed}
                  </ErrorNotice>
                </div>
              )}
            </Conversation>
          ) : (
            <EmptyChat onPick={say} />
          )}
          <div className="grid gap-2 p-4 pt-2 lg:px-6 lg:pb-6">
            {order.data && <OrderStatusStrip key={order.data.id} order={order.data} />}
            <Button size="lg" className="w-full lg:hidden" onClick={() => setCart(true)}>
              <Icon name="cart" />
              <CartSummary />
            </Button>
            <Composer
              inputRef={composer}
              onSend={say}
              onStop={() => void stop()}
              busy={busy}
              canStop={!placing}
              disabled={!ready}
              last={messages
                .filter(({ role }) => role === "user")
                .map(textOf)
                .at(-1)}
              placeholder={editing ? t.chat.composerEditing : t.chat.composerPlaceholder}
            />
          </div>
        </div>
      </section>
      <aside
        aria-label={t.cart.title}
        className="hidden min-h-0 flex-col border-l border-subtle bg-surface-1 lg:flex"
      >
        {panel}
      </aside>
      <Sheet open={cart} onClose={() => setCart(false)} title={t.cart.title} side="bottom">
        {panel}
      </Sheet>
    </div>
  );
}

function EmptyChat({ onPick }: { onPick: (text: string) => void }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-4 lg:px-6">
      <div className="flex min-h-full flex-col justify-center gap-4 py-6">
        <h1 className="text-display text-strong">{t.chat.emptyTitle}</h1>
        <p className="text-muted">{t.chat.emptyHint}</p>
        <ul className="flex flex-wrap gap-2">
          {t.chat.examples.map((example) => (
            <li key={example}>
              <Button size="sm" onClick={() => onPick(example)}>
                {example}
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
