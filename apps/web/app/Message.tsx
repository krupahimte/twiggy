import type { ReactNode } from "react";

/** A short message that takes the place of a page's content. */
export function Message({
  title,
  hint,
  children,
}: {
  title: string;
  hint: string;
  children: ReactNode;
}) {
  return (
    <div className="m-auto grid max-w-md justify-items-start gap-4 p-6">
      <div className="grid gap-1">
        <h1 className="text-h1 text-strong">{title}</h1>
        <p className="text-muted">{hint}</p>
      </div>
      {children}
    </div>
  );
}
