import type { ReactNode } from "react";
import { Icon } from "./Icon";

export function FieldError({ id, children }: { id?: string; children?: ReactNode }) {
  if (!children) return null;
  return (
    <p id={id} role="alert" className="text-small text-danger">
      {children}
    </p>
  );
}

/** A problem that belongs to a whole form or panel, with an optional way out. */
export function ErrorNotice({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div
      role="alert"
      className="enter-fade flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md bg-danger-muted px-3 py-2.5 text-small text-default"
    >
      <Icon name="alert" className="size-4 text-danger" />
      <p className="min-w-40 flex-1">{children}</p>
      {action}
    </div>
  );
}
