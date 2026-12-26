"use client";

import type { CartItemResponse, CartResponse } from "@twiggy/schemas";
import { type ReactNode, type Ref, useEffect, useRef, useState } from "react";
import { Button, IconButton } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { Modal } from "@/components/primitives/Modal";
import { ErrorNotice } from "@/components/primitives/Notice";
import { rupees } from "@/lib/format";
import { t } from "@/lib/strings";
import { DishRow, Price } from "./DishRow";

const MAX_QUANTITY = 50;

/** Briefly tints the rows that were added or changed, whoever did it. */
export function useFlash<T extends { id: string; quantity: number }>(
  items: T[],
  colorOf: (item: T) => string = () => "var(--color-primary-muted)",
) {
  const rows = useRef(new Map<string, HTMLElement>());
  const before = useRef<Map<string, number> | null>(null);
  const color = useRef(colorOf);
  color.current = colorOf;
  useEffect(() => {
    const now = new Map(items.map((item) => [item.id, item.quantity]));
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (before.current && !still) {
      for (const item of items) {
        if (before.current.get(item.id) === item.quantity) continue;
        rows.current
          .get(item.id)
          ?.animate([{ backgroundColor: color.current(item) }, {}], { duration: 400 });
      }
    }
    before.current = now;
  }, [items]);
  return (id: string) => (row: HTMLElement | null) => {
    if (row) rows.current.set(id, row);
    else rows.current.delete(id);
  };
}

export interface CartPanelProps {
  cart: CartResponse;
  /** While a change is on its way, no other can start. */
  busy?: boolean;
  error?: string | null;
  onQuantity: (id: string, quantity: number) => void;
  onRemove: (id: string) => void;
  onClear: () => void;
  onPreview: () => void;
  /** Genie is busy, so it cannot take the request yet. */
  previewOff?: boolean;
}

export function CartPanel({
  cart,
  busy = false,
  error,
  onQuantity,
  onRemove,
  onClear,
  onPreview,
  previewOff = false,
}: CartPanelProps) {
  const [asking, setAsking] = useState<"asking" | "clearing" | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const rowRef = useFlash(cart.items);
  const count = cart.items.reduce((sum, item) => sum + item.quantity, 0);

  // Otherwise the question would come back when an assistant adds the next dish.
  if (asking && count === 0) setAsking(null);

  // The buttons in a removed row are gone, so the focus moves to the heading.
  const remove = (id: string) => {
    onRemove(id);
    heading.current?.focus();
  };

  return (
    <CartFrame
      headingRef={heading}
      action={
        count > 0 && (
          <Button variant="ghost" size="sm" onClick={() => !busy && setAsking("asking")}>
            {t.cart.clear}
          </Button>
        )
      }
      count={count}
    >
      {error && (
        <div className="px-4 pb-3">
          <ErrorNotice>{error}</ErrorNotice>
        </div>
      )}
      {count === 0 ? (
        <p className="px-4 py-2 text-muted">{t.cart.empty}</p>
      ) : (
        <>
          <ul className="min-h-0 flex-1 overflow-y-auto">
            {cart.items.map((item) => (
              <li key={item.id} ref={rowRef(item.id)} className="px-4 py-3">
                <DishRow name={item.dish_name}>
                  <Price>{rupees(item.price_paise * item.quantity)}</Price>
                </DishRow>
                <div className="mt-1 -ml-2 flex items-center justify-between">
                  <Stepper item={item} busy={busy} onQuantity={onQuantity} />
                  <IconButton
                    label={t.cart.remove(item.dish_name)}
                    aria-disabled={busy || undefined}
                    onClick={() => !busy && remove(item.id)}
                    className="-mr-2"
                  >
                    <Icon name="trash" />
                  </IconButton>
                </div>
              </li>
            ))}
          </ul>
          <div className="grid gap-3 border-t border-subtle p-4">
            <p className="flex items-baseline justify-between">
              <span>{t.cart.subtotal}</span>
              <Price>{rupees(cart.subtotal_paise)}</Price>
            </p>
            <Button
              variant="primary"
              size="lg"
              aria-disabled={previewOff || undefined}
              onClick={() => !previewOff && onPreview()}
            >
              {t.cart.preview}
            </Button>
          </div>
        </>
      )}
      <Modal
        open={asking !== null}
        onClose={() => setAsking(null)}
        title={t.cart.clearTitle}
        hint={t.cart.clearHint}
        focusFallback={heading}
      >
        {asking === "clearing" && !busy && error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="flex justify-end gap-2">
          <Button onClick={() => setAsking(null)}>{t.cancel}</Button>
          <Button
            variant="danger"
            loading={busy}
            onClick={() => {
              setAsking("clearing");
              onClear();
            }}
          >
            {t.cart.clearConfirm}
          </Button>
        </div>
      </Modal>
    </CartFrame>
  );
}

export function Stepper({
  item,
  busy,
  onQuantity,
}: {
  item: Pick<CartItemResponse, "id" | "dish_name" | "quantity">;
  busy: boolean;
  onQuantity: CartPanelProps["onQuantity"];
}) {
  const { id, dish_name: name, quantity } = item;
  const step = (by: number) => {
    const next = quantity + by;
    const blocked = busy || next < 1 || next > MAX_QUANTITY;
    return {
      "aria-disabled": blocked || undefined,
      onClick: () => !blocked && onQuantity(id, next),
    };
  };
  return (
    <div className="flex items-center">
      <IconButton label={t.cart.fewer(name)} {...step(-1)}>
        <Icon name="minus" />
      </IconButton>
      <span className="min-w-6 text-center tabular-nums" aria-live="polite">
        <span className="sr-only">{t.cart.quantity(name, quantity)}</span>
        <span aria-hidden="true">{quantity}</span>
      </span>
      <IconButton label={t.cart.more(name)} {...step(1)}>
        <Icon name="plus" />
      </IconButton>
    </div>
  );
}

function CartFrame({
  headingRef,
  count,
  action,
  children,
}: {
  headingRef?: Ref<HTMLHeadingElement>;
  count?: number;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex min-h-14 items-center gap-2 px-4 max-lg:pr-14">
        <h2 ref={headingRef} tabIndex={-1} className="text-h2 text-strong">
          {t.cart.title}
        </h2>
        <p role="status" className="flex-1 text-small text-muted">
          {count ? t.cart.count(count) : ""}
        </p>
        {action}
      </div>
      {children}
    </div>
  );
}

export function CartSkeleton() {
  return (
    <CartFrame>
      <p role="status" className="sr-only">
        {t.cart.loading}
      </p>
      <div aria-hidden="true" className="grid gap-6 px-4 py-3">
        {["w-3/4", "w-1/2", "w-2/3"].map((width) => (
          <div key={width} className="grid gap-2">
            <div className={`skeleton h-4 ${width}`} />
            <div className="skeleton h-4 w-20" />
          </div>
        ))}
      </div>
    </CartFrame>
  );
}

export function CartFailed({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <CartFrame>
      <div className="px-4">
        <ErrorNotice
          action={
            <Button size="sm" onClick={onRetry}>
              {t.retry}
            </Button>
          }
        >
          {message}
        </ErrorNotice>
      </div>
    </CartFrame>
  );
}
