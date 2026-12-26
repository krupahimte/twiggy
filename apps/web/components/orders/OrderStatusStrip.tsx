import type { OrderStatus, OrderSummary } from "@twiggy/schemas";
import { time } from "@/lib/format";
import { t } from "@/lib/strings";

const STEPS: OrderStatus[] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const COLORS: Record<OrderStatus, string> = {
  PLACED: "bg-(--text-color-muted)",
  ACCEPTED: "bg-info",
  PREPARING: "bg-info",
  OUT_FOR_DELIVERY: "bg-primary",
  DELIVERED: "bg-success",
  CANCELLED: "bg-danger",
};

/** How far the order is. It stays above the composer until the food has arrived. */
export function OrderStatusStrip({ order }: { order: OrderSummary }) {
  const { status, placed_at: placed, eta_minutes: eta, restaurant } = order;
  const reached = STEPS.indexOf(status);
  const over = status === "DELIVERED" || status === "CANCELLED";
  const arrival = new Date(new Date(placed).getTime() + eta * 60_000);
  return (
    <article
      aria-label={t.order.label}
      className="enter-up grid gap-2 rounded-md border border-subtle bg-surface-1 px-3 py-2.5"
    >
      <div className="flex flex-wrap items-center gap-x-2 text-small">
        <span aria-hidden="true" className={`size-2 rounded-full ${COLORS[status]}`} />
        <p role="status" className="font-medium text-strong">
          {t.order.status[status]}
        </p>
        <p className="min-w-0 flex-1 truncate text-muted">{restaurant.name}</p>
        {!over && <p className="text-muted tabular-nums">{t.order.arrives(time(arrival))}</p>}
      </div>
      <div aria-hidden="true" className="flex gap-1">
        {STEPS.map((step, i) => (
          <span
            key={step}
            className={`h-1 flex-1 rounded-full transition-colors duration-(--duration-slow) ${i <= reached ? COLORS[status] : "bg-surface-2"}`}
          />
        ))}
      </div>
    </article>
  );
}
