"use client";

import type { DishResponse, GroupResponse, OrderPreviewResponse } from "@twiggy/schemas";
import { type ReactNode, useEffect, useState } from "react";
import { Brand } from "@/app/Brand";
import { Message } from "@/app/Message";
import { GuardrailCard } from "@/components/chat/GuardrailCard";
import { PlacingCard } from "@/components/chat/LiveConfirmation";
import { GroupCart } from "@/components/group/GroupCart";
import { GroupMenu } from "@/components/group/GroupMenu";
import { ShareLink, useNow } from "@/components/group/ShareLink";
import { Button, ButtonLink } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { Sheet } from "@/components/primitives/Modal";
import { ErrorNotice } from "@/components/primitives/Notice";
import { ApiError } from "@/lib/api-client/errors";
import { rupees, timeLeft } from "@/lib/format";
import { blockReason, keptLink, peopleIn } from "@/lib/group/group";
import { useGroupChanges, useGroupRoom, usePlaceGroup } from "@/lib/group/useGroupRoom";
import { t } from "@/lib/strings";

const GONE = new Set(["GROUP_PARTICIPANT_NOT_FOUND", "AUTH_TOKEN_MISSING", "AUTH_SESSION_EXPIRED"]);

export function GroupRoom({ groupId }: { groupId: string }) {
  const { group, news } = useGroupRoom(groupId);
  if (group.data) return <Room group={group.data} news={news} />;
  const outside = group.error instanceof ApiError && GONE.has(group.error.code ?? "");
  return (
    <main id="content" className="flex min-h-dvh">
      {outside ? (
        <Message title={t.errors.notFound} hint={group.error?.message ?? ""}>
          <ButtonLink href="/">{t.errors.home}</ButtonLink>
        </Message>
      ) : group.error ? (
        <div className="m-auto max-w-md p-6">
          <ErrorNotice
            action={
              <Button size="sm" onClick={() => void group.refetch()}>
                {t.retry}
              </Button>
            }
          >
            {group.error.message}
          </ErrorNotice>
        </div>
      ) : (
        <p role="status" className="m-auto text-muted">
          {t.group.loading}
        </p>
      )}
    </main>
  );
}

function Room({ group, news }: { group: GroupResponse; news: string }) {
  const { id, status } = group;
  const now = useNow();
  const { add, change, remove, review } = useGroupChanges(id);
  const [sheet, setSheet] = useState(false);
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [link, setLink] = useState<string | null>(null);
  useEffect(() => setLink(keptLink(id)), [id]);

  if (status === "expired") {
    return (
      <main id="content" className="flex min-h-dvh">
        <Message title={t.group.ended} hint={t.group.endedHint}>
          <ButtonLink href="/chat" variant="primary">
            {t.group.start}
          </ButtonLink>
        </Message>
      </main>
    );
  }

  const isHost = group.participants.some(
    (one) => one.id === group.my_participant_id && one.is_host,
  );
  const latest = [add, change, remove, review].reduce((a, b) =>
    b.submittedAt > a.submittedAt ? b : a,
  );
  const busy = latest.isPending;
  const block = blockReason(latest.error, group.my_participant_id);
  const left = now === null ? "" : (timeLeft(group.expires_at, now) ?? t.group.over);
  const count = group.items.reduce((sum, item) => sum + item.quantity, 0);

  const onAdd = (dish: DishResponse, shared: boolean) => add.mutate({ dish: dish.id, shared });
  const onReview = () => {
    if (!busy) review.mutate(status, { onSuccess: setPreview });
  };

  const notice = (
    <>
      {block ? (
        <GuardrailCard
          title={t.group.blockTitle}
          reason={block}
          action={t.group.dismiss}
          onSuggest={() => latest.reset()}
        />
      ) : (
        latest.error && <ErrorNotice>{latest.error.message}</ErrorNotice>
      )}
    </>
  );
  const problem = latest.error !== null;

  const cart =
    preview && isHost && status !== "ordered" ? (
      <Review
        key={preview.confirmation_id}
        group={group}
        preview={preview}
        busy={busy}
        onEdit={() => setPreview(null)}
        onAgain={onReview}
      />
    ) : (
      <GroupCart
        group={group}
        busy={busy}
        onQuantity={(item, quantity) => change.mutate({ item, quantity })}
        onRemove={(item) => remove.mutate(item)}
        notice={problem && notice}
      >
        <NextStep
          status={status}
          isHost={isHost}
          empty={count === 0}
          loading={review.isPending}
          onReview={onReview}
        />
      </GroupCart>
    );

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-1 border-b border-subtle px-4 py-2 lg:px-6">
        <Brand href={isHost ? "/chat" : "/"} />
        <div className="min-w-0 flex-1">
          <h1 className="text-h3 text-strong">
            {t.group.title} · {t.group.people(group.participants.length)}
          </h1>
          <p className="truncate text-small text-muted">
            {t.group.from(group.restaurant.name)}
            {status === "open" && left && (
              <span className="tabular-nums"> · {t.group.ends(left)}</span>
            )}
          </p>
        </div>
        {isHost && (
          <ButtonLink href="/chat" size="sm" variant="ghost" className="max-sm:hidden">
            {t.group.toChat}
          </ButtonLink>
        )}
      </header>
      <p role="status" className="sr-only">
        {news}
      </p>
      <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,1fr)_380px] lg:grid-rows-1">
        <main id="content" className="min-h-0 overflow-y-auto">
          <div className="mx-auto grid max-w-[760px] gap-6 p-4 lg:p-6">
            {isHost && status === "open" && (
              <div className="rounded-lg border border-subtle bg-surface-1 p-4">
                <ShareLink
                  groupId={id}
                  url={link}
                  expiresAt={group.expires_at}
                  joined={group.participants.length - 1}
                  most={group.max_participants - 1}
                />
              </div>
            )}
            {/* On small screens the cart is closed, and a refusal must not hide in it. */}
            {problem && add.error && <div className="lg:hidden">{notice}</div>}
            <GroupMenu
              groupId={id}
              isHost={isHost}
              open={status === "open"}
              adding={add.isPending ? add.variables.dish : null}
              onAdd={onAdd}
            />
          </div>
        </main>
        <aside
          aria-label={t.group.cart}
          className="hidden min-h-0 flex-col border-l border-subtle bg-surface-1 lg:flex"
        >
          {cart}
        </aside>
        <div className="border-t border-subtle p-4 lg:hidden">
          <Button size="lg" className="w-full" onClick={() => setSheet(true)}>
            <Icon name="cart" />
            <span className="flex-1 text-left">{t.cart.open}</span>
            <span className="tabular-nums">
              {t.cart.count(count)} · {rupees(group.grand_total_paise)}
            </span>
          </Button>
        </div>
        <Sheet open={sheet} onClose={() => setSheet(false)} title={t.group.cart} side="bottom">
          {cart}
        </Sheet>
      </div>
    </div>
  );
}

function NextStep({
  status,
  isHost,
  empty,
  loading,
  onReview,
}: {
  status: GroupResponse["status"];
  isHost: boolean;
  empty: boolean;
  loading: boolean;
  onReview: () => void;
}): ReactNode {
  if (status === "ordered") {
    return (
      <>
        <p role="status" className="flex items-center gap-2">
          <Icon name="check" className="size-4 text-success" />
          {isHost ? t.group.orderedHost : t.group.ordered}
        </p>
        {isHost && (
          <ButtonLink href="/chat" variant="primary" size="lg">
            {t.group.follow}
          </ButtonLink>
        )}
      </>
    );
  }
  if (!isHost) {
    return (
      <p role="status" className="text-small text-muted">
        {status === "closed" ? t.group.closed : t.group.waiting}
      </p>
    );
  }
  return (
    <>
      <Button
        variant="primary"
        size="lg"
        loading={loading}
        aria-disabled={empty || undefined}
        onClick={() => !empty && onReview()}
      >
        {status === "open" ? t.group.review : t.group.reviewAgain}
      </Button>
      <p className="text-small text-muted">
        {status === "open" ? t.group.reviewHint : t.group.closedHost}
      </p>
    </>
  );
}

function Review({
  group,
  preview,
  busy,
  onEdit,
  onAgain,
}: {
  group: GroupResponse;
  preview: OrderPreviewResponse;
  busy: boolean;
  onEdit: () => void;
  onAgain: () => void;
}) {
  const order = usePlaceGroup(group.id);
  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-4 max-lg:pt-14">
      <PlacingCard
        preview={preview}
        order={order}
        placed={order.isSuccess}
        replaced={false}
        changed={group.grand_total_paise !== preview.total_paise}
        busy={busy}
        onPlaced={() => {}}
        onEdit={onEdit}
        onAgain={onAgain}
      >
        <h3 className="mt-4 text-body-strong text-strong">{t.group.breakdown}</h3>
        <ul className="mt-1 grid gap-1">
          {peopleIn(group).map((one) => (
            <li key={one.id} className="flex items-baseline justify-between gap-3">
              <span className="min-w-0 break-words">{one.name}</span>
              <span className="tabular-nums">{rupees(one.own + one.share)}</span>
            </li>
          ))}
        </ul>
      </PlacingCard>
    </div>
  );
}
