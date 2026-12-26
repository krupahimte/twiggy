"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import type { Allergen, Diet, GroupInviteResponse, ProfileResponse } from "@twiggy/schemas";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { Message } from "@/app/Message";
import { Button, ButtonLink } from "@/components/primitives/Button";
import { Input } from "@/components/primitives/Field";
import { AllergenPicker, DietPicker } from "@/components/primitives/FoodRules";
import { ErrorNotice, FieldError } from "@/components/primitives/Notice";
import { api } from "@/lib/api-client/client";
import { ApiError } from "@/lib/api-client/errors";
import { comeBackTo } from "@/lib/group/group";
import { isSignedOut, useMe } from "@/lib/queries";
import { t } from "@/lib/strings";

const s = t.group.join;

export function Join({ token }: { token: string }) {
  const router = useRouter();
  const me = useMe();
  const invite = useQuery({ queryKey: ["invite", token], queryFn: () => api.invite(token) });
  const id = invite.data?.group_id;
  // Someone who opens the link again must not join a second time as another person.
  const member = useQuery({
    queryKey: ["group", id],
    queryFn: () => api.group(id ?? ""),
    enabled: id !== undefined,
    retry: false,
  });
  const inside = member.isSuccess;
  useEffect(() => {
    if (id && inside) router.replace(`/group/${id}`);
  }, [id, inside, router]);

  if (invite.error) {
    const ended = invite.error instanceof ApiError && invite.error.status === 410;
    const expired = invite.error instanceof ApiError && invite.error.code === "GROUP_EXPIRED";
    return (
      <Message
        title={expired ? t.group.ended : t.errors.notFound}
        hint={expired ? t.group.endedHint : invite.error.message}
      >
        {invite.error instanceof ApiError && invite.error.unreachable ? (
          <Button onClick={() => void invite.refetch()}>{t.retry}</Button>
        ) : (
          <ButtonLink href="/chat" variant={ended ? "primary" : "secondary"}>
            {t.group.start}
          </ButtonLink>
        )}
      </Message>
    );
  }
  const known = me.isSuccess || isSignedOut(me.error);
  if (!invite.data || inside || member.isPending || !(known || me.error)) {
    return (
      <p role="status" className="m-auto text-muted">
        {s.loading}
      </p>
    );
  }
  return <Form token={token} invite={invite.data} profile={me.data?.profile} />;
}

function Form({
  token,
  invite,
  profile,
}: {
  token: string;
  invite: GroupInviteResponse;
  profile?: ProfileResponse | null;
}) {
  const router = useRouter();
  const ids = useId();
  const name = useRef<HTMLInputElement>(null);
  const [tried, setTried] = useState(false);
  const [called, setCalled] = useState("");
  const [diet, setDiet] = useState<Diet | null>(profile?.diet ?? null);
  const [allergens, setAllergens] = useState<Allergen[] | null>(profile?.allergens ?? null);
  const [share, setShare] = useState(true);
  const join = useMutation({
    mutationFn: api.joinGroup.bind(null, invite.group_id),
    onSuccess: () => router.push(`/group/${invite.group_id}`),
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (join.isPending || join.isSuccess) return;
    if (!called.trim() || !diet || !allergens) {
      setTried(true);
      if (!called.trim()) name.current?.focus();
      return;
    }
    join.mutate({
      share_token: token,
      name: called.trim(),
      diet,
      allergens,
      share_allergens_with_host: share,
    });
  };
  return (
    <form method="post" noValidate onSubmit={submit} className="grid gap-6">
      <div className="grid gap-1">
        <h1 className="text-h1 text-strong">{s.title}</h1>
        <p className="text-muted">
          {s.about(invite.restaurant_summary.name, invite.participants_count)}
        </p>
      </div>
      {join.error && <ErrorNotice>{join.error.message}</ErrorNotice>}
      <Input
        ref={name}
        label={s.name}
        hint={s.nameHint}
        value={called}
        onChange={(event) => setCalled(event.target.value)}
        autoComplete="given-name"
        maxLength={60}
        error={tried && !called.trim() ? s.nameMissing : null}
      />
      {profile ? (
        <p className="text-muted">{s.asYou}</p>
      ) : (
        <>
          <div className="grid gap-2">
            <h2 id={`${ids}-diet`} className="text-body-strong">
              {s.diet}
            </h2>
            <DietPicker value={diet} onChange={setDiet} labelledBy={`${ids}-diet`} />
            <FieldError>{tried && !diet && s.dietMissing}</FieldError>
          </div>
          <div className="grid gap-2">
            <h2 id={`${ids}-allergens`} className="text-body-strong">
              {s.allergens}
            </h2>
            <AllergenPicker
              value={allergens}
              onChange={setAllergens}
              labelledBy={`${ids}-allergens`}
            />
            <FieldError>{tried && !allergens && s.allergensMissing}</FieldError>
          </div>
        </>
      )}
      <div className="flex items-start gap-3">
        <input
          id={`${ids}-share`}
          type="checkbox"
          checked={share}
          onChange={(event) => setShare(event.target.checked)}
          aria-describedby={`${ids}-share-hint`}
          className="mt-1 size-4 shrink-0 accent-primary-fill"
        />
        <div>
          <label htmlFor={`${ids}-share`} className="text-body-strong">
            {s.shareAllergens}
          </label>
          <p id={`${ids}-share-hint`} className="text-small text-muted">
            {s.shareAllergensHint}
          </p>
        </div>
      </div>
      <div className="grid gap-2">
        <Button
          type="submit"
          variant="primary"
          size="lg"
          loading={join.isPending || join.isSuccess}
        >
          {s.submit}
        </Button>
        {!profile && (
          <ButtonLink
            href="/login"
            variant="ghost"
            size="lg"
            onClick={() => comeBackTo(`/join/${token}`)}
          >
            {s.signIn}
          </ButtonLink>
        )}
      </div>
    </form>
  );
}
