"use client";

import type { Allergen, Diet } from "@twiggy/schemas";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Input, Select, Textarea } from "@/components/primitives/Field";
import { AllergenPicker, DietPicker } from "@/components/primitives/FoodRules";
import { ErrorNotice, FieldError } from "@/components/primitives/Notice";
import { CITIES } from "@/lib/cities";
import { toPaise } from "@/lib/format";
import { isSignedOut, useMe, useUpdateProfile } from "@/lib/queries";
import { t } from "@/lib/strings";
import { SessionEnded } from "../SessionEnded";

const STEPS = [
  { title: t.onboarding.dietTitle, hint: t.onboarding.dietHint },
  { title: t.onboarding.allergensTitle, hint: t.onboarding.allergensHint },
  { title: t.onboarding.deliveryTitle, hint: t.onboarding.deliveryHint },
] as const;

/** Saved once at the end, because the API refuses a profile without diet and allergens. */
export function Onboarding() {
  const router = useRouter();
  const me = useMe();
  const save = useUpdateProfile();
  const heading = useRef<HTMLHeadingElement>(null);
  const [step, setStep] = useState(0);
  const [tried, setTried] = useState(false);
  const [diet, setDiet] = useState<Diet | null>(null);
  const [allergens, setAllergens] = useState<Allergen[] | null>(null);
  const [city, setCity] = useState("");
  const [address, setAddress] = useState("");
  const [budget, setBudget] = useState("500");

  // Also what leads on after saving. Someone who already has a profile must not overwrite it here.
  const complete = Boolean(me.data?.profile);
  useEffect(() => {
    if (complete) router.replace("/chat");
  }, [complete, router]);

  if (isSignedOut(me.error)) return <SessionEnded />;

  const budgetPaise = toPaise(budget);
  const ready = [
    diet !== null,
    allergens !== null,
    Boolean(city && address.trim() && budgetPaise !== null),
  ];

  const go = (next: number) => {
    setTried(false);
    setStep(next);
    heading.current?.focus();
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!ready[step]) return setTried(true);
    if (step < STEPS.length - 1) return go(step + 1);
    if (!diet || !allergens || budgetPaise === null || save.isPending || complete) return;
    save.mutate({
      diet,
      allergens,
      city,
      address: address.trim(),
      default_budget_paise: budgetPaise,
    });
  };

  const { title, hint } = STEPS[step] ?? STEPS[0];
  return (
    <form method="post" noValidate onSubmit={submit} className="grid gap-6">
      <Progress step={step} />
      <div className="grid gap-1">
        <h1 id="step" ref={heading} tabIndex={-1} className="text-h1 text-strong">
          {title}
        </h1>
        <p className="text-muted">{hint}</p>
      </div>

      {step === 0 && (
        <div className="grid gap-2">
          <DietPicker value={diet} onChange={setDiet} labelledBy="step" />
          <FieldError>{tried && !diet && t.onboarding.dietMissing}</FieldError>
        </div>
      )}
      {step === 1 && (
        <div className="grid gap-2">
          <AllergenPicker value={allergens} onChange={setAllergens} labelledBy="step" />
          <FieldError>{tried && !allergens && t.onboarding.allergensMissing}</FieldError>
        </div>
      )}
      {step === 2 && (
        <div className="grid gap-4">
          <Select
            label={t.profile.city}
            value={city}
            onChange={(event) => setCity(event.target.value)}
            error={tried && !city ? t.profile.cityMissing : null}
          >
            <option value="" disabled>
              {t.profile.cityPlaceholder}
            </option>
            {CITIES.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </Select>
          <Textarea
            label={t.profile.address}
            hint={t.profile.addressHint}
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            autoComplete="street-address"
            maxLength={2000}
            error={tried && !address.trim() ? t.profile.addressMissing : null}
          />
          <Input
            label={t.profile.budget}
            hint={t.profile.budgetHint}
            value={budget}
            onChange={(event) => setBudget(event.target.value)}
            inputMode="numeric"
            error={tried && budgetPaise === null ? t.profile.budgetInvalid : null}
          />
          {save.error && <ErrorNotice>{save.error.message}</ErrorNotice>}
        </div>
      )}

      <div className="flex justify-between gap-2">
        {step > 0 ? (
          <Button size="lg" variant="ghost" className="-ml-5" onClick={() => go(step - 1)}>
            {t.back}
          </Button>
        ) : (
          <span />
        )}
        <Button type="submit" size="lg" variant="primary" loading={save.isPending || complete}>
          {step < STEPS.length - 1 ? t.next : t.onboarding.finish}
        </Button>
      </div>
    </form>
  );
}

function Progress({ step }: { step: number }) {
  return (
    <div className="flex items-center gap-2">
      <p className="sr-only">{t.onboarding.progress(step + 1, STEPS.length)}</p>
      {STEPS.map(({ title }, at) => (
        <span
          key={title}
          className={`size-2 rounded-full transition-colors duration-(--duration-base) ${at <= step ? "bg-primary" : "bg-(--border-color-strong)"}`}
        />
      ))}
    </div>
  );
}
