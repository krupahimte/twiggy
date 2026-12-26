"use client";

import type { UseMutationResult } from "@tanstack/react-query";
import type {
  CartItemResponse,
  OrderDetail,
  OrderPlaceRequest,
  OrderPreviewResponse,
} from "@twiggy/schemas";
import { type ReactNode, useState } from "react";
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

interface Props {
  preview: OrderPreviewResponse;
  placed: boolean;
  replaced: boolean;
  busy: boolean;
  onPlaced: (placed: Placed) => void;
  onEdit: () => void;
  onAgain: () => void;
}

/** The card for a preview of the user's own cart. */
export function LiveConfirmation(props: Props) {
  const cart = useCart();
  const changed =
    !cart.isFetching &&
    Boolean(cart.data) &&
    key(cart.data?.items ?? []) !== key(props.preview.items);
  return <PlacingCard {...props} order={usePlaceOrder()} changed={changed} />;
}

/** The card for one preview, with a button that really orders. It doesn't need the model. */
export function PlacingCard({
  preview,
  placed,
  replaced,
  busy,
  onPlaced,
  onEdit,
  onAgain,
  order,
  changed,
  children,
}: Props & {
  order: UseMutationResult<OrderDetail, Error, OrderPlaceRequest>;
  /** What would be ordered is no longer what the card shows. */
  changed: boolean;
  children?: ReactNode;
}) {
  const late = useExpired();
  const [failure, setFailure] = useState<Error | null>(null);
  const { confirmation_id } = preview;

  const expired =
    late || (order.error instanceof ApiError && order.error.code === "CONFIRMATION_EXPIRED");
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
      >
        {children}
      </ConfirmationCard>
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
