"use client";

import type { DishResponse } from "@twiggy/schemas";
import { useId, useState } from "react";
import { DishRow, dietOf, Price } from "@/components/cart/DishRow";
import { Button } from "@/components/primitives/Button";
import { ErrorNotice } from "@/components/primitives/Notice";
import { rupees } from "@/lib/format";
import { useGroupMenu } from "@/lib/group/useGroupRoom";
import { t } from "@/lib/strings";

export function GroupMenu({
  groupId,
  isHost,
  open,
  adding,
  onAdd,
}: {
  groupId: string;
  isHost: boolean;
  /** Without it the menu is only for reading. */
  open: boolean;
  /** The dish that is on its way into the cart. */
  adding: string | null;
  onAdd: (dish: DishResponse, shared: boolean) => void;
}) {
  const menu = useGroupMenu(groupId);
  const [query, setQuery] = useState("");
  const id = useId();
  if (menu.error) {
    return (
      <ErrorNotice
        action={
          <Button size="sm" onClick={() => void menu.refetch()}>
            {t.retry}
          </Button>
        }
      >
        {menu.error.message}
      </ErrorNotice>
    );
  }
  const wanted = query.trim().toLocaleLowerCase();
  const found = menu.data?.filter(({ name }) => name.toLocaleLowerCase().includes(wanted));
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 id={id} className="text-h2 text-strong">
          {t.group.menu}
        </h2>
        <input
          type="search"
          aria-label={t.group.search}
          placeholder={t.group.search}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="field h-11 sm:h-9 sm:max-w-56"
        />
      </div>
      {!found ? (
        <MenuSkeleton />
      ) : found.length === 0 ? (
        <p className="text-muted">{t.group.noMatch}</p>
      ) : (
        <ul aria-labelledby={id} className="divide-y divide-(--border-color-subtle)">
          {found.map((dish) => (
            <li key={dish.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
              <div className="min-w-0 flex-1 basis-60">
                <DishRow
                  name={dish.name}
                  diet={dietOf(dish)}
                  spice={dish.spice_level}
                  prepMinutes={dish.prep_time_min}
                >
                  <Price>{rupees(dish.price_paise)}</Price>
                </DishRow>
                {dish.allergens.length > 0 && (
                  <p className="mt-0.5 text-small text-muted">
                    {dish.allergens.map((one) => t.allergens[one]).join(", ")}
                  </p>
                )}
              </div>
              {!dish.is_available ? (
                <p className="text-small text-muted">{t.group.soldOut}</p>
              ) : (
                open && (
                  <div className="ml-auto flex gap-2">
                    {isHost && (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t.group.shareLabel(dish.name)}
                        aria-disabled={adding !== null || undefined}
                        onClick={() => adding === null && onAdd(dish, true)}
                      >
                        {t.group.share}
                      </Button>
                    )}
                    <Button
                      size="sm"
                      aria-label={t.group.addLabel(dish.name)}
                      loading={adding === dish.id}
                      aria-disabled={adding !== null || undefined}
                      onClick={() => adding === null && onAdd(dish, false)}
                    >
                      {t.group.add}
                    </Button>
                  </div>
                )
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function MenuSkeleton() {
  return (
    <div aria-hidden="true" className="grid gap-6 py-3">
      {["w-1/2", "w-2/3", "w-2/5", "w-3/5"].map((width) => (
        <div key={width} className="grid gap-2">
          <div className={`skeleton h-4 ${width}`} />
          <div className="skeleton h-4 w-24" />
        </div>
      ))}
    </div>
  );
}
