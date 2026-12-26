import { DishRow, dietOf, Price } from "@/components/cart/DishRow";
import { Button } from "@/components/primitives/Button";
import type { DishChoice } from "@/lib/agent/tools";
import { rupees } from "@/lib/format";
import { t } from "@/lib/strings";

/** Up to three dishes to pick from. Without `onPick` they are only a record of what was shown. */
export function DishChoices({
  message,
  dishes,
  onPick,
}: {
  message: string;
  dishes: DishChoice[];
  onPick?: (text: string) => void;
}) {
  return (
    <div className="grid gap-3">
      <p>{message}</p>
      <ul className="divide-y divide-(--border-color-subtle) rounded-md border border-subtle">
        {dishes.map(({ dish, restaurant }, i) => (
          <li key={dish.id} className="flex items-center gap-3 px-3 py-2.5">
            <div className="min-w-0 flex-1">
              <DishRow
                name={dish.name}
                diet={dietOf(dish)}
                spice={dish.spice_level}
                prepMinutes={restaurant?.eta_minutes == null ? dish.prep_time_min : undefined}
              >
                <Price>{rupees(dish.price_paise)}</Price>
              </DishRow>
              {restaurant && (
                <p className="mt-0.5 text-small break-words text-muted">
                  {[
                    restaurant.name,
                    restaurant.eta_minutes !== null && t.restaurant.eta(restaurant.eta_minutes),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              )}
            </div>
            {onPick && (
              <Button
                size="sm"
                aria-label={t.choices.addLabel(dish.name)}
                onClick={() => onPick(t.choices.pick[i] ?? "")}
              >
                {t.choices.add}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
