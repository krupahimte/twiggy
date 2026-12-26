import type { ReactNode } from "react";
import { GenieProvider } from "@/lib/genie";
import { AppShell } from "./AppShell";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <GenieProvider>
      <AppShell>{children}</AppShell>
    </GenieProvider>
  );
}
