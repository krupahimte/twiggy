import type { Diet, DishResponse } from "@twiggy/schemas";
import type { ReactNode } from "react";
import { DietBadge } from "@/components/primitives/DietBadge";
import { Icon } from "@/components/primitives/Icon";
import { t } from "@/lib/strings";

export function dietOf(dish: Pick<DishResponse, "is_veg" | "is_jain" | "is_eggetarian">): Diet {
  if (dish.is_jain) return "jain";
  if (dish.is_veg) return "veg";
  return dish.is_eggetarian ? "eggetarian" : "nonveg";
}

export interface DishRowProps {
  name: string;
  /** Left out where the API doesn't say, as in the cart. Never guessed from the name. */
  diet?: Diet;
  spice?: number;
  prepMinutes?: number;
  /** The price in a list, or price and quantity in the cart. */
  children: ReactNode;
}

export function DishRow({ name, diet, spice, prepMinutes, children }: DishRowProps) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0 flex-1">
        <p className="flex items-baseline gap-2 text-body-strong text-strong">
          {diet && <DietBadge diet={diet} />}
          <span className="min-w-0 break-words">{name}</span>
        </p>
        {(spice !== undefined || prepMinutes !== undefined) && (
          <p className="mt-0.5 flex items-center gap-3 text-small text-muted">
            {spice !== undefined && (
              <span className="flex items-center gap-1">
                <Icon name="chili" className="size-3.5" />
                {t.dish.spice(spice)}
              </span>
            )}
            {prepMinutes !== undefined && (
              <span className="flex items-center gap-1">
                <Icon name="clock" className="size-3.5" />
                {t.dish.prep(prepMinutes)}
              </span>
            )}
          </p>
        )}
      </div>
      {children}
    </div>
  );
}

export function Price({ children }: { children: string }) {
  return <span className="text-price text-strong tabular-nums">{children}</span>;
}
