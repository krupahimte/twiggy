import type { Person } from "@/lib/group/group";

/** Initials on the person's color. The name always stands next to it. */
export function Avatar({ person }: { person: Pick<Person, "color" | "initials"> }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-flex size-6 shrink-0 items-center justify-center rounded-full text-meta text-bg ${person.color.fill}`}
    >
      {person.initials}
    </span>
  );
}
