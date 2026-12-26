import { DietBadge } from "@/components/primitives/DietBadge";
import type { Person } from "@/lib/group/group";
import { t } from "@/lib/strings";
import { Avatar } from "./Avatar";

const LOOK =
  "inline-flex h-11 shrink-0 items-center gap-2 rounded-md border px-2.5 text-small transition-colors duration-(--duration-fast) sm:h-8";
const look = (on: boolean) =>
  `${LOOK} ${on ? "border-transparent bg-primary-muted font-medium text-primary-ink" : "border-strong hover:bg-surface-2"}`;

/** Everyone in the group. Picking someone shows only their dishes. */
export function ParticipantStrip({
  people,
  picked,
  onPick,
}: {
  people: Person[];
  picked: string | null;
  onPick: (id: string | null) => void;
}) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset is for form fields, and these are filters.
    <div
      role="group"
      aria-label={t.group.filter}
      className="flex shrink-0 gap-2 overflow-x-auto px-4 py-2"
    >
      <button
        type="button"
        aria-pressed={picked === null}
        onClick={() => onPick(null)}
        className={look(picked === null)}
      >
        {t.group.everyone}
      </button>
      {people.map((person) => (
        <button
          key={person.id}
          type="button"
          aria-pressed={picked === person.id}
          onClick={() => onPick(picked === person.id ? null : person.id)}
          className={`enter-fade ${look(picked === person.id)}`}
        >
          <Avatar person={person} />
          <span className="max-w-32 truncate">{person.isMe ? t.group.you : person.name}</span>
          {person.is_host && !person.isMe && person.name !== t.group.host && (
            <span className="text-meta text-muted">{t.group.host}</span>
          )}
          <DietBadge diet={person.diet} />
        </button>
      ))}
    </div>
  );
}
