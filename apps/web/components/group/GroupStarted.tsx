"use client";

import type { GroupCreatedResponse } from "@twiggy/schemas";
import { useEffect } from "react";
import { ButtonLink } from "@/components/primitives/Button";
import { timeLeft } from "@/lib/format";
import { keepLink } from "@/lib/group/group";
import { t } from "@/lib/strings";
import { CopyLink, useNow } from "./ShareLink";

/** Shown in the chat when Genie has started a group. The model itself never sees the link. */
export function GroupStarted({ made }: { made: GroupCreatedResponse }) {
  const now = useNow();
  const left = now === null ? null : timeLeft(made.expires_at, now);
  // The group's page needs it too, and the API won't tell it again.
  useEffect(() => keepLink(made.id, made.share_url), [made]);
  return (
    <article
      aria-label={t.group.title}
      className="grid w-full max-w-[560px] gap-3 rounded-lg border border-subtle bg-surface-1 p-4"
    >
      <div>
        <h2 className="text-h3 text-strong">{t.group.link.title}</h2>
        <p className="text-small text-muted">{t.group.link.hint}</p>
      </div>
      <CopyLink url={made.share_url} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-small text-muted tabular-nums">
          {now !== null && (left ? t.group.ends(left) : t.group.ended)}
        </p>
        <ButtonLink href={`/group/${made.id}`} size="sm">
          {t.group.link.open}
        </ButtonLink>
      </div>
    </article>
  );
}
