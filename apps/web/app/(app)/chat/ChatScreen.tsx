"use client";

import Link from "next/link";
import { useState } from "react";
import { CartSummary, LiveCart } from "@/components/cart/LiveCart";
import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { Sheet } from "@/components/primitives/Modal";
import { useMe } from "@/lib/queries";
import { t } from "@/lib/strings";
import { UnfinishedProfile } from "../UnfinishedProfile";

export function ChatScreen() {
  const me = useMe();
  const [cart, setCart] = useState(false);
  return (
    <div className="grid h-full lg:grid-cols-[minmax(0,1fr)_320px]">
      <section className="flex min-h-0 flex-col" aria-label={t.nav.chat}>
        <div className="hidden h-14 shrink-0 items-center border-b border-subtle px-6 lg:flex">
          <p className="text-h3 text-strong">{t.chat.title}</p>
        </div>
        <div className="mx-auto flex min-h-0 w-full max-w-[760px] flex-1 flex-col">
          {me.data?.profile === null ? <UnfinishedProfile /> : <EmptyChat />}
          <div className="grid gap-2 p-4 pt-2 lg:px-6 lg:pb-6">
            <Button size="lg" className="w-full lg:hidden" onClick={() => setCart(true)}>
              <Icon name="cart" />
              <CartSummary />
            </Button>
            <Composer />
          </div>
        </div>
      </section>
      <aside
        aria-label={t.cart.title}
        className="hidden min-h-0 flex-col border-l border-subtle bg-surface-1 lg:flex"
      >
        <LiveCart />
      </aside>
      <Sheet open={cart} onClose={() => setCart(false)} title={t.cart.title} side="bottom">
        <LiveCart />
      </Sheet>
    </div>
  );
}

function EmptyChat() {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-4 lg:px-6">
      <div className="flex min-h-full flex-col justify-center gap-4 py-6">
        <h1 className="text-display text-strong">{t.chat.emptyTitle}</h1>
        <div className="grid gap-2">
          <p className="text-muted">{t.chat.emptyHint}</p>
          <ul className="grid gap-1.5">
            {t.chat.examples.map((example) => (
              <li key={example}>{example}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

/** Switched off until there is an agent to answer. */
function Composer() {
  return (
    <div className="grid gap-2">
      <div className="flex items-end gap-2">
        <textarea
          rows={1}
          disabled
          aria-label={t.chat.composer}
          aria-describedby="composer-note"
          placeholder={t.chat.composerPlaceholder}
          className="field h-11 flex-1 resize-none py-2.5"
        />
        <Button variant="primary" size="lg" disabled>
          {t.chat.send}
        </Button>
      </div>
      <p id="composer-note" className="text-small text-muted">
        {t.chat.notYetBefore}
        <Link
          href="/settings/tokens"
          className="font-medium text-primary-ink underline underline-offset-4"
        >
          {t.chat.notYetLink}
        </Link>
      </p>
    </div>
  );
}
