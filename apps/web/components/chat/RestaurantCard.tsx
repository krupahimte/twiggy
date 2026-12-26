import type { RestaurantSummary } from "@twiggy/schemas";
import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { t } from "@/lib/strings";

/** The description is written by the restaurant, so it is only ever shown as plain text. */
export function RestaurantCard({
  restaurant,
  onMenu,
}: {
  restaurant: RestaurantSummary;
  onMenu: () => void;
}) {
  const { name, rating, cuisines, eta_minutes: eta, is_open: open, description } = restaurant;
  const facts = [cuisines.join(", "), eta !== null && t.restaurant.eta(eta)].filter(Boolean);
  return (
    <article className="flex min-h-18 min-w-0 items-center gap-3 rounded-md border border-subtle bg-bg px-3 py-1.5">
      <div className="min-w-0 flex-1">
        <h3 className="flex items-baseline gap-2 text-body-strong text-strong">
          <span className="truncate">{name}</span>
          <span className="flex items-center gap-1 self-center text-small tabular-nums">
            <Icon name="star" className="size-3.5" />
            <span className="sr-only">{t.restaurant.rating(rating)}</span>
            <span aria-hidden="true">{rating.toFixed(1)}</span>
          </span>
          {!open && <span className="text-small text-danger">{t.restaurant.closed}</span>}
        </h3>
        <p className="truncate text-small text-muted">{facts.join(" · ")}</p>
        {description && <p className="truncate text-small">{description}</p>}
      </div>
      <Button variant="ghost" size="sm" onClick={onMenu}>
        {t.restaurant.menu}
      </Button>
    </article>
  );
}
