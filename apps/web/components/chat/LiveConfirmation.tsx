"use client";

import type { CartItemResponse, OrderPreviewResponse } from "@twiggy/schemas";
import { useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Modal } from "@/components/primitives/Modal";
import type { Placed } from "@/lib/agent/messages";
import { ApiError } from "@/lib/api-client/errors";
import { useCart, usePlaceOrder } from "@/lib/queries";
import { t } from "@/lib/strings";
import { ConfirmationCard, useExpired } from "./ConfirmationCard";

const key = (items: CartItemResponse[]) =>
  items
    .map((item) => `${item.dish_id} ${item.quantity} ${item.price_paise}`)
    .sort()
    .join("|");

/** Whether an error leaves open if there is an order now. */
const isUnclear = (error: Error) =>
  !(error instanceof ApiError) || error.unreachable || error.code === "CONFIRMATION_CONSUMED";

/** The card for one preview, with a button that really orders. It doesn't need the model. */
export function LiveConfirmation({
  preview,
  placed,
  replaced,
  busy,
  onPlaced,
  onEdit,
  onAgain,
}: {
  preview: OrderPreviewResponse;
  placed: boolean;
  replaced: boolean;
  busy: boolean;
  onPlaced: (placed: Placed) => void;
  onEdit: () => void;
  onAgain: () => void;
}) {
  const order = usePlaceOrder();
  const cart = useCart();
  const late = useExpired();
  const [failure, setFailure] = useState<Error | null>(null);
  const { confirmation_id } = preview;

  const expired =
    late || (order.error instanceof ApiError && order.error.code === "CONFIRMATION_EXPIRED");
  const changed = !cart.isFetching && cart.data && key(cart.data.items) !== key(preview.items);
  const state = placed
    ? "placed"
    : order.isPending
      ? "placing"
      : replaced
        ? "replaced"
        : expired
          ? "expired"
          : changed
            ? "changed"
            : "open";

  const place = () => {
    setFailure(null);
    order.mutate(
      { confirmation_id, budget_confirmed: preview.requires_budget_confirm },
      {
        onSuccess: ({ id }) => onPlaced({ confirmation_id, order_id: id }),
        onError: setFailure,
      },
    );
  };
  const unclear = failure !== null && isUnclear(failure);
  return (
    <>
      <ConfirmationCard
        preview={preview}
        state={state}
        busy={busy}
        onEdit={onEdit}
        onConfirm={place}
        onAgain={onAgain}
      />
      <Modal
        open={failure !== null}
        onClose={() => setFailure(null)}
        title={unclear ? t.order.unknownTitle : t.order.failedTitle}
        hint={unclear ? t.order.unknownHint : failure?.message}
      >
        <div className="flex justify-end gap-2">
          <Button onClick={() => setFailure(null)}>{t.close}</Button>
          {unclear && (
            <Button variant="primary" onClick={place}>
              {t.retry}
            </Button>
          )}
        </div>
      </Modal>
    </>
  );
}
