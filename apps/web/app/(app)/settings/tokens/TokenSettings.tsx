"use client";

import type { TokenSummary } from "@twiggy/schemas";
import { type FormEvent, type RefObject, useRef, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Input } from "@/components/primitives/Field";
import { Icon } from "@/components/primitives/Icon";
import { Modal } from "@/components/primitives/Modal";
import { ErrorNotice } from "@/components/primitives/Notice";
import { day } from "@/lib/format";
import { useCreateToken, useRevokeToken, useTokens } from "@/lib/queries";
import { t } from "@/lib/strings";

export function TokenSettings() {
  const tokens = useTokens();
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<TokenSummary | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <div className="grid gap-6 py-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="grid max-w-[52ch] gap-1">
          <h1 ref={heading} tabIndex={-1} className="text-h1 text-strong">
            {t.tokens.title}
          </h1>
          <p className="text-muted">{t.tokens.hint}</p>
        </div>
        <Button variant="primary" onClick={() => setCreating(true)}>
          {t.tokens.generate}
        </Button>
      </div>

      {tokens.data ? (
        tokens.data.items.length ? (
          <ul className="divide-y divide-(--border-color-subtle) border-y border-subtle">
            {tokens.data.items.map((token) => (
              <li key={token.id} className="flex items-center gap-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="text-body-strong break-words text-strong">{token.label}</p>
                  <p className="text-small text-muted">
                    {t.tokens.created(day(token.created_at))} ·{" "}
                    {token.last_used_at ? t.tokens.used(day(token.last_used_at)) : t.tokens.unused}
                  </p>
                </div>
                <Button
                  size="sm"
                  aria-label={t.tokens.revokeLabel(token.label)}
                  onClick={() => setRevoking(token)}
                >
                  {t.tokens.revoke}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="border-y border-subtle py-6">{t.tokens.empty}</p>
        )
      ) : tokens.error ? (
        <ErrorNotice
          action={
            <Button size="sm" onClick={() => void tokens.refetch()}>
              {t.retry}
            </Button>
          }
        >
          {tokens.error.message}
        </ErrorNotice>
      ) : (
        <div className="grid gap-4 border-y border-subtle py-4">
          <p role="status" className="sr-only">
            {t.tokens.loading}
          </p>
          <div className="skeleton h-4 w-40" />
          <div className="skeleton h-4 w-64" />
        </div>
      )}

      {creating && <CreateToken onClose={() => setCreating(false)} />}
      {revoking && (
        <RevokeToken token={revoking} focusFallback={heading} onClose={() => setRevoking(null)} />
      )}
    </div>
  );
}

/** Mounted only while open, so the raw token is forgotten as soon as it closes. */
function CreateToken({ onClose }: { onClose: () => void }) {
  const create = useCreateToken();
  const [label, setLabel] = useState("");
  const [tried, setTried] = useState(false);
  const raw = create.data?.token;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    if (label.trim() && !create.isPending) create.mutate(label.trim());
  };
  if (raw) {
    return (
      <Modal open sticky onClose={onClose} title={t.tokens.readyTitle} hint={t.tokens.readyHint}>
        <RawToken value={raw} />
        <div className="flex justify-end">
          <Button onClick={onClose}>{t.done}</Button>
        </div>
      </Modal>
    );
  }
  return (
    // Closing while the token is being made would lose the only look at it.
    <Modal open sticky={create.isPending} onClose={onClose} title={t.tokens.generateTitle}>
      <form method="post" noValidate onSubmit={submit} className="grid gap-5">
        <Input
          label={t.tokens.label}
          hint={t.tokens.labelHint}
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          maxLength={120}
          autoComplete="off"
          error={tried && !label.trim() ? t.tokens.labelMissing : create.error?.message}
        />
        <div className="flex justify-end gap-2">
          <Button onClick={() => !create.isPending && onClose()}>{t.cancel}</Button>
          <Button type="submit" variant="primary" loading={create.isPending}>
            {t.tokens.create}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function RawToken({ value }: { value: string }) {
  const field = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      field.current?.select();
      setCopied(false);
    }
  };
  return (
    <div className="grid gap-2">
      <div className="flex gap-2">
        <input
          ref={field}
          readOnly
          value={value}
          aria-label={t.tokens.value}
          onFocus={(event) => event.target.select()}
          className="field h-11 min-w-0 flex-1 font-mono text-mono"
        />
        <Button variant="primary" size="lg" onClick={copy}>
          <Icon name={copied ? "check" : "copy"} />
          {copied ? t.tokens.copied : t.tokens.copy}
        </Button>
      </div>
      <p role="status" className="text-small text-danger">
        {copied === false && t.tokens.copyFailed}
        {copied && <span className="sr-only">{t.tokens.copied}</span>}
      </p>
    </div>
  );
}

function RevokeToken({
  token,
  focusFallback,
  onClose,
}: {
  token: TokenSummary;
  focusFallback: RefObject<HTMLElement | null>;
  onClose: () => void;
}) {
  const revoke = useRevokeToken();
  return (
    <Modal
      open
      sticky
      onClose={onClose}
      title={t.tokens.revokeTitle(token.label)}
      hint={t.tokens.revokeHint}
      focusFallback={focusFallback}
    >
      {revoke.error && <ErrorNotice>{revoke.error.message}</ErrorNotice>}
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>{t.cancel}</Button>
        <Button
          variant="danger"
          loading={revoke.isPending}
          onClick={() => revoke.mutate(token.id, { onSuccess: onClose })}
        >
          {t.tokens.revoke}
        </Button>
      </div>
    </Modal>
  );
}
