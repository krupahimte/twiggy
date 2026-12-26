"use client";

import { type Allergen, type Diet, DietSchema } from "@twiggy/schemas";
import { useId } from "react";
import { t } from "@/lib/strings";
import { ChoiceChip } from "./Chip";
import { DietBadge } from "./DietBadge";

export function DietPicker({
  value,
  onChange,
  labelledBy,
}: {
  value: Diet | null;
  onChange: (diet: Diet) => void;
  labelledBy: string;
}) {
  const name = useId();
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className="grid gap-2">
      {DietSchema.options.map((diet) => (
        <label
          key={diet}
          className="flex items-center gap-3 rounded-md border border-strong px-3 py-2.5 transition-colors duration-(--duration-fast) hover:bg-surface-1 has-checked:border-primary has-checked:bg-primary-muted has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-primary"
        >
          <input
            type="radio"
            name={name}
            value={diet}
            checked={value === diet}
            onChange={() => onChange(diet)}
            aria-labelledby={`${name}-${diet}`}
            aria-describedby={`${name}-${diet}-hint`}
            className="size-4 accent-primary-fill outline-none"
          />
          <span className="flex-1">
            <span id={`${name}-${diet}`} className="block text-body-strong">
              {t.diets[diet].name}
            </span>
            <span id={`${name}-${diet}-hint`} className="block text-small">
              {t.diets[diet].hint}
            </span>
          </span>
          <span aria-hidden="true">
            <DietBadge diet={diet} />
          </span>
        </label>
      ))}
    </div>
  );
}

const ALLERGENS = Object.keys(t.allergens) as Allergen[];

/**
 * `null` means the question is still open. An empty list means "no allergies", and only the
 * user's own click on that answer produces one.
 */
export function AllergenPicker({
  value,
  onChange,
  labelledBy,
}: {
  value: Allergen[] | null;
  onChange: (allergens: Allergen[] | null) => void;
  labelledBy: string;
}) {
  const toggle = (allergen: Allergen, on: boolean) => {
    const others = (value ?? []).filter((one) => one !== allergen);
    const next = on ? [...others, allergen] : others;
    onChange(next.length ? next : null);
  };
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset needs its own legend, but the visible heading already names this group.
    <div role="group" aria-labelledby={labelledBy} className="grid gap-4">
      <div className="flex flex-wrap gap-2">
        {ALLERGENS.map((allergen) => (
          <ChoiceChip
            key={allergen}
            checked={value?.includes(allergen) ?? false}
            onChange={(on) => toggle(allergen, on)}
          >
            {t.allergens[allergen]}
          </ChoiceChip>
        ))}
      </div>
      <div>
        <ChoiceChip checked={value?.length === 0} onChange={(on) => onChange(on ? [] : null)}>
          {t.profile.noAllergens}
        </ChoiceChip>
      </div>
    </div>
  );
}
