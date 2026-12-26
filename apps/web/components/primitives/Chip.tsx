import type { ReactNode } from "react";
import { Icon } from "./Icon";

const LOOK =
  "relative inline-flex min-h-6 items-center gap-1 rounded-sm border px-2 text-small max-sm:min-h-11 max-sm:px-3";

/** A checkbox that looks like a chip. The real checkbox keeps it usable by keyboard. */
export function ChoiceChip({
  checked,
  onChange,
  children,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
}) {
  return (
    <label
      className={`${LOOK} transition-colors duration-(--duration-fast) has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-primary ${
        checked
          ? "border-transparent bg-primary-muted text-primary-ink"
          : "border-strong text-default hover:bg-surface-2"
      }`}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="absolute inset-0 appearance-none outline-none"
      />
      {checked && <Icon name="check" className="size-3" />}
      {children}
    </label>
  );
}
