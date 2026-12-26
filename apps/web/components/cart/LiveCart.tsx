"use client";

import { rupees } from "@/lib/format";
import { useCart, useCartChanges } from "@/lib/queries";
import { t } from "@/lib/strings";
import { CartFailed, CartPanel, type CartPanelProps, CartSkeleton } from "./CartPanel";

/** The cart panel with the user's own cart in it. */
export function LiveCart({
  onPreview,
  previewOff,
}: Pick<CartPanelProps, "onPreview" | "previewOff">) {
  const cart = useCart();
  const { change, remove, clear } = useCartChanges();
  if (cart.data) {
    // One queue handles all three, so the newest attempt is the one to report.
    const latest = [change, remove, clear].reduce((a, b) =>
      b.submittedAt > a.submittedAt ? b : a,
    );
    return (
      <CartPanel
        cart={cart.data}
        busy={latest.isPending || cart.isFetching}
        error={latest.error?.message}
        onQuantity={(id, quantity) => change.mutate({ id, quantity })}
        onRemove={(id) => remove.mutate(id)}
        onClear={() => clear.mutate()}
        onPreview={onPreview}
        previewOff={previewOff}
      />
    );
  }
  if (cart.error)
    return <CartFailed message={cart.error.message} onRetry={() => void cart.refetch()} />;
  return <CartSkeleton />;
}

/** One line for the button that opens the cart on small screens. */
export function CartSummary() {
  const { data } = useCart();
  const count = data?.items.reduce((sum, item) => sum + item.quantity, 0);
  return (
    <>
      <span className="flex-1 text-left">{t.cart.open}</span>
      {data && count ? (
        <span className="tabular-nums">
          {t.cart.count(count)} · {rupees(data.subtotal_paise)}
        </span>
      ) : null}
    </>
  );
}
