import type { ReactNode } from "react";

/** `user` is the person ordering, on the right. `agent` is Genie, on the left. */
export function ChatBubble({ from, children }: { from: "user" | "agent"; children: ReactNode }) {
  const side =
    from === "user" ? "ml-auto bg-primary-muted" : "mr-auto bg-surface-1 border border-subtle";
  return (
    <div className={`w-fit max-w-[85%] rounded-lg px-4 py-2.5 break-words text-default ${side}`}>
      {children}
    </div>
  );
}
