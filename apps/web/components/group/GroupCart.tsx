"use client";

import type { GroupItemResponse, GroupResponse } from "@twiggy/schemas";
import { type ReactNode, useId, useRef, useState } from "react";
import { Stepper, useFlash } from "@/components/cart/CartPanel";
import { DishRow, Price } from "@/components/cart/DishRow";
import { IconButton } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { rupees } from "@/lib/format";
import { type Person, peopleIn } from "@/lib/group/group";
import { t } from "@/lib/strings";
import { Avatar } from "./Avatar";
import { ParticipantStrip } from "./ParticipantStrip";

export interface GroupCartProps {
  group: GroupResponse;
  busy: boolean;
  onQuantity: (id: string, quantity: number) => void;
  onRemove: (id: string) => void;
  /** Above the list, such as why a dish was refused. */
  notice?: ReactNode;
  /** Below the total: what the viewer can do next. */
  children?: ReactNode;
}

/** Everyone's dishes. The host can change all of them, and others only their own. */
export function GroupCart({ group, busy, onQuantity, onRemove, notice, children }: GroupCartProps) {
  const [picked, setPicked] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const people = peopleIn(group);
  const colors = new Map(people.map(({ id, color }) => [id, color.css]));
  const rowRef = useFlash(
    group.items,
    (item) => `color-mix(in srgb, ${colors.get(item.participant_id)} 22%, transparent)`,
  );
  const isHost = people.some((one) => one.isMe && one.is_host);
  const shared = group.items.filter((item) => item.is_shared);
  const shown = people.filter(({ id }) => picked === null || picked === id);
  const { status } = group;

  const row = (item: GroupItemResponse) => {
    const mine = isHost || item.participant_id === group.my_participant_id;
    return (
      <li key={item.id} ref={rowRef(item.id)} className="enter-fade py-2 pr-4 pl-3">
        <DishRow name={item.dish_name}>
          <Price>{rupees(item.price_paise * item.quantity)}</Price>
        </DishRow>
        {/* After closing, the host can still take a sold-out dish out, but nobody adds more. */}
        {mine && (status === "open" || (status === "closed" && isHost)) ? (
          <div className="-ml-2 flex items-center justify-between">
            {status === "open" ? (
              <Stepper item={item} busy={busy} onQuantity={onQuantity} />
            ) : (
              <Quantity item={item} className="ml-2" />
            )}
            <IconButton
              label={t.cart.remove(item.dish_name)}
              aria-disabled={busy || undefined}
              onClick={() => {
                if (busy) return;
                onRemove(item.id);
                heading.current?.focus();
              }}
              className="-mr-2"
            >
              <Icon name="trash" />
            </IconButton>
          </div>
        ) : (
          <Quantity item={item} />
        )}
      </li>
    );
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex min-h-14 items-center gap-2 px-4 max-lg:pr-14">
        <h2 ref={heading} tabIndex={-1} className="text-h2 text-strong">
          {t.group.cart}
        </h2>
        <p className="flex-1 text-small text-muted">{t.group.people(people.length)}</p>
      </div>
      <ParticipantStrip people={people} picked={picked} onPick={setPicked} />
      {notice && <div className="px-4 py-2">{notice}</div>}
      <div className="min-h-0 flex-1 overflow-y-auto pb-4">
        {shown.map((person) => (
          <Section key={person.id} person={person} hasShared={shared.length > 0}>
            {person.items.map(row)}
          </Section>
        ))}
        {picked === null && shared.length > 0 && (
          <section aria-label={t.group.shared} className="mt-4">
            <div className="flex items-baseline justify-between gap-2 px-4 py-1">
              <h3 className="flex items-center gap-2 text-body-strong text-strong">
                <Icon name="group" className="size-5 text-muted" />
                {t.group.shared}
              </h3>
              <span className="tabular-nums">{rupees(group.shared_total_paise)}</span>
            </div>
            <ul className="ml-4 border-l-2 border-strong">{shared.map(row)}</ul>
          </section>
        )}
      </div>
      <div className="grid gap-3 border-t border-subtle p-4">
        <p className="flex items-baseline justify-between text-h3 text-strong">
          <span>{t.group.total}</span>
          <span className="tabular-nums">{rupees(group.grand_total_paise)}</span>
        </p>
        {children}
      </div>
    </div>
  );
}

function Quantity({ item, className = "" }: { item: GroupItemResponse; className?: string }) {
  return (
    <p className={`text-small text-muted tabular-nums ${className}`}>
      {t.order.times(item.quantity)} {rupees(item.price_paise)}
    </p>
  );
}

function Section({
  person,
  hasShared,
  children,
}: {
  person: Person;
  hasShared: boolean;
  children: ReactNode[];
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="mt-3">
      <div className="flex items-start justify-between gap-2 px-4 py-1">
        <h3 id={id} className="flex min-w-0 items-center gap-2 text-body-strong text-strong">
          <Avatar person={person} />
          <span className="min-w-0 break-words">
            {person.name}
            {person.isMe && <span className="font-normal text-muted"> ({t.group.you})</span>}
          </span>
        </h3>
        <p className="text-right tabular-nums">
          {rupees(person.own)}
          {hasShared && (
            <span className="block text-small text-muted">
              {t.group.withShare(rupees(person.own + person.share))}
            </span>
          )}
        </p>
      </div>
      {person.allergens && person.allergens.length > 0 && (
        <p className="px-4 pb-1 pl-12 text-small text-muted">
          {person.allergens.map((one) => t.allergens[one]).join(", ")}
        </p>
      )}
      {children.length > 0 ? (
        <ul className={`ml-4 border-l-2 ${person.color.line}`}>{children}</ul>
      ) : (
        <p className={`ml-4 border-l-2 py-2 pl-3 text-small text-muted ${person.color.line}`}>
          {person.isMe ? t.group.nothingMine : t.group.nothing}
        </p>
      )}
    </section>
  );
}
