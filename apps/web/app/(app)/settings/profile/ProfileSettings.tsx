"use client";

import type { Allergen, ProfilePatchRequest, ProfileResponse } from "@twiggy/schemas";
import { type FormEvent, type ReactNode, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Input, Select, Textarea } from "@/components/primitives/Field";
import { AllergenPicker, DietPicker } from "@/components/primitives/FoodRules";
import { Icon } from "@/components/primitives/Icon";
import { Modal } from "@/components/primitives/Modal";
import { ErrorNotice, FieldError } from "@/components/primitives/Notice";
import { CITIES } from "@/lib/cities";
import { toPaise } from "@/lib/format";
import { useForget, useMe, useUpdateProfile } from "@/lib/queries";
import { t } from "@/lib/strings";
import { UnfinishedProfile } from "../../UnfinishedProfile";

export function ProfileSettings() {
  const { data } = useMe();
  if (!data) return null;
  if (!data.profile) return <UnfinishedProfile />;
  return <Sections profile={data.profile} />;
}

const key = (allergens: Allergen[] | null) => allergens && [...allergens].sort().join();

function Sections({ profile }: { profile: ProfileResponse }) {
  const [diet, setDiet] = useState(profile.diet);
  const [allergens, setAllergens] = useState<Allergen[] | null>(profile.allergens);
  const [city, setCity] = useState(profile.city);
  const [address, setAddress] = useState("");
  const [budget, setBudget] = useState(String(profile.default_budget_paise / 100));
  const budgetPaise = toPaise(budget);
  // Someone's city may be spelled differently, or be one we don't serve yet.
  const cities = CITIES.includes(profile.city) ? CITIES : [profile.city, ...CITIES];

  return (
    <div className="divide-y divide-(--border-color-subtle)">
      <h1 className="sr-only">{t.profile.title}</h1>
      <Section
        heading={t.profile.diet}
        headingId="diet"
        dirty={diet !== profile.diet}
        changes={{ diet }}
      >
        <DietPicker value={diet} onChange={setDiet} labelledBy="diet" />
      </Section>
      <Section
        heading={t.profile.allergens}
        headingId="allergens"
        dirty={key(allergens) !== key(profile.allergens)}
        changes={allergens && { allergens }}
        problem={t.onboarding.allergensMissing}
      >
        <AllergenPicker value={allergens} onChange={setAllergens} labelledBy="allergens" />
      </Section>
      <Section dirty={city !== profile.city} changes={{ city }}>
        <Select
          label={t.profile.city}
          value={city}
          onChange={(event) => setCity(event.target.value)}
        >
          {cities.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </Select>
      </Section>
      <Section
        dirty={address !== ""}
        changes={address.trim() ? { address: address.trim() } : null}
        problem={t.profile.addressMissing}
        onSaved={() => setAddress("")}
      >
        <Textarea
          label={t.profile.address}
          hint={profile.has_address ? t.profile.addressSaved : t.profile.addressHint}
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          autoComplete="street-address"
          maxLength={2000}
        />
      </Section>
      <Section
        dirty={budgetPaise !== profile.default_budget_paise}
        changes={budgetPaise === null ? null : { default_budget_paise: budgetPaise }}
        problem={t.profile.budgetInvalid}
      >
        <Input
          label={t.profile.budget}
          hint={t.profile.budgetHint}
          value={budget}
          onChange={(event) => setBudget(event.target.value)}
          inputMode="numeric"
        />
      </Section>
      <Memory />
    </div>
  );
}

function Memory() {
  const forget = useForget();
  const [asking, setAsking] = useState(false);
  const close = () => setAsking(false);
  return (
    <section aria-labelledby="memory" className="grid justify-items-start gap-4 py-8">
      <div className="grid gap-1">
        <h2 id="memory" className="text-h2 text-strong">
          {t.memory.title}
        </h2>
        <p className="text-muted">{t.memory.hint}</p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => setAsking(true)}>{t.memory.forget}</Button>
        <p role="status" className="text-small text-success">
          {forget.data && t.memory.done(forget.data.forgotten)}
        </p>
      </div>
      <Modal
        open={asking}
        sticky={forget.isPending}
        onClose={close}
        title={t.memory.sureTitle}
        hint={t.memory.sureHint}
      >
        {forget.error && <ErrorNotice>{forget.error.message}</ErrorNotice>}
        <div className="flex justify-end gap-2">
          <Button onClick={close}>{t.cancel}</Button>
          <Button
            variant="danger"
            loading={forget.isPending}
            onClick={() => forget.mutate(undefined, { onSuccess: close })}
          >
            {t.memory.confirm}
          </Button>
        </div>
      </Modal>
    </section>
  );
}

/** One setting that is saved on its own, so a mistake in another cannot hold it back. */
function Section({
  heading,
  headingId,
  dirty,
  changes,
  problem,
  onSaved,
  children,
}: {
  heading?: string;
  headingId?: string;
  dirty: boolean;
  /** `null` when what was entered cannot be saved. */
  changes: ProfilePatchRequest | null;
  problem?: string;
  onSaved?: () => void;
  children: ReactNode;
}) {
  const save = useUpdateProfile();
  const [tried, setTried] = useState(false);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!dirty || save.isPending) return;
    setTried(!changes);
    if (changes) save.mutate(changes, { onSuccess: onSaved });
  };
  return (
    <form method="post" noValidate onSubmit={submit} className="grid gap-4 py-8">
      {heading && (
        <h2 id={headingId} className="text-h2 text-strong">
          {heading}
        </h2>
      )}
      {children}
      <FieldError>{tried && dirty && !changes && problem}</FieldError>
      {save.error && <ErrorNotice>{save.error.message}</ErrorNotice>}
      <div className="flex items-center gap-3">
        <Button type="submit" loading={save.isPending} aria-disabled={!dirty || undefined}>
          {t.save}
        </Button>
        <p role="status" className="flex items-center gap-1 text-small text-success">
          {save.isSuccess && !dirty && (
            <>
              <Icon name="check" />
              {t.saved}
            </>
          )}
        </p>
      </div>
    </form>
  );
}
