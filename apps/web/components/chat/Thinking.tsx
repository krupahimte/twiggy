"use client";

import { useEffect, useState } from "react";
import { t } from "@/lib/strings";

/** Shows that Genie is thinking, and says so if it takes a while. */
export function Thinking() {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), 1500);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="flex h-6 items-center gap-2 text-small text-muted">
      <span aria-hidden="true" className="flex gap-1">
        {[0, 150, 300].map((delay) => (
          <span
            key={delay}
            className="size-1.5 animate-[pulse_1s_infinite] rounded-full bg-current"
            style={{ animationDelay: `${delay}ms` }}
          />
        ))}
      </span>
      {long && t.chat.thinking}
    </p>
  );
}
