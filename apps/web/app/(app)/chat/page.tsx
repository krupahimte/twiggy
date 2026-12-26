import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { ChatScreen } from "./ChatScreen";

export const metadata: Metadata = { title: t.nav.chat };

export default function ChatPage() {
  return <ChatScreen />;
}
