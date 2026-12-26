"use client";

import type { OrderPreviewResponse } from "@twiggy/schemas";
import { type ReactNode, useEffect, useState } from "react";
import { Price } from "@/components/cart/DishRow";
import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { rupees } from "@/lib/format";
import { t } from "@/lib/strings";

export type CardState = "open" | "placing" | "placed" | "expired" | "replaced" | "changed";

interface Props {
  preview: OrderPreviewResponse;
  state: CardState;
  /** Genie is busy, so nothing can be sent or confirmed. */
  busy?: boolean;
  onEdit: () => void;
  onConfirm: () => void;
  onAgain: () => void;
  /** More about the order, such as who pays what in a group. */
  children?: ReactNode;
}

/** What will be ordered and what it costs. Nothing is ordered until this is confirmed. */
export function ConfirmationCard({
  preview,
  state,
  busy = false,
  onEdit,
  onConfirm,
  onAgain,
  children,
}: Props) {
  const total = rupees(preview.total_paise);
  const usable = state === "open" || state === "placing";
  return (
    <article
      aria-label={t.order.review}
      className={`rounded-lg border border-l-[3px] border-subtle bg-bg p-4 ${usable ? "border-l-primary shadow-2" : ""}`}
    >
      <h2 className="text-h3 text-strong">{t.order.review}</h2>
      <p className="text-small text-muted">
        {t.order.from} {preview.restaurant.name}
      </p>
      <ul className="my-3 grid gap-2 border-y border-subtle py-3">
        {preview.items.map((item) => (
          <li key={item.id} className="flex items-baseline gap-2">
            <span className="text-muted tabular-nums">{t.order.times(item.quantity)}</span>
            <span className="min-w-0 flex-1 break-words">{item.dish_name}</span>
            <Price>{rupees(item.price_paise * item.quantity)}</Price>
          </li>
        ))}
      </ul>
      <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
        <dt className="text-muted">{t.order.delivery}</dt>
        <dd className="text-right">
          {t.order.eta(preview.eta_minutes)}
          <span className="block text-small text-muted">{t.order.toSaved}</span>
        </dd>
        <dt className="self-center text-h2 text-strong">{t.order.total}</dt>
        <dd className="text-right text-h2 text-strong tabular-nums">{total}</dd>
      </dl>
      {children}
      {usable ? (
        <Actions
          preview={preview}
          total={total}
          placing={state === "placing"}
          busy={busy}
          onEdit={onEdit}
          onConfirm={onConfirm}
        />
      ) : (
        <div className="mt-4 flex min-h-8 flex-wrap items-center justify-between gap-2">
          <p role="status" className="flex items-center gap-2">
            {state === "placed" && <Icon name="check" className="size-4 text-success" />}
            {t.order[state]}
          </p>
          {(state === "expired" || state === "changed") && (
            <Button size="sm" aria-disabled={busy || undefined} onClick={() => !busy && onAgain()}>
              {t.order.again}
            </Button>
          )}
        </div>
      )}
    </article>
  );
}

function Actions({
  preview,
  total,
  placing,
  busy,
  onEdit,
  onConfirm,
}: Pick<Props, "preview" | "onEdit" | "onConfirm"> & {
  total: string;
  placing: boolean;
  busy: boolean;
}) {
  const large = preview.requires_budget_confirm;
  const [sure, setSure] = useState(false);
  const confirm = () => {
    if (busy) return;
    if (large && !sure) setSure(true);
    else onConfirm();
  };
  return (
    <>
      {large && (
        <p className="mt-4 flex items-start gap-2 rounded-md border border-warning px-3 py-2 text-small">
          <Icon name="alert" className="mt-px size-4 text-warning" />
          {t.order.large(total, rupees(preview.budget_cap_paise))}
        </p>
      )}
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <Button
          aria-disabled={placing || busy || undefined}
          onClick={() => !placing && !busy && onEdit()}
        >
          {t.order.edit}
        </Button>
        <Button
          variant="primary"
          loading={placing}
          aria-disabled={busy || undefined}
          onClick={confirm}
        >
          {sure ? t.order.confirmLarge(total) : t.order.confirm}
        </Button>
      </div>
    </>
  );
}

// As long as the API keeps a preview.
const VALID_MS = 120_000;

/** Counts from when the card appeared, because the visitor's clock may be wrong. */
export function useExpired(): boolean {
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setExpired(true), VALID_MS);
    return () => clearTimeout(timer);
  }, []);
  return expired;
}
