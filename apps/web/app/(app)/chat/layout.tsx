import type { ReactNode } from "react";
import { ChatScreen } from "./ChatScreen";

/** The chat belongs to both addresses, so that voice mode opens over it without a new start. */
export default function ChatLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <ChatScreen />
      {children}
    </>
  );
}
