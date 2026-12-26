import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { Brand } from "../Brand";
import { Onboarding } from "./Onboarding";

export const metadata: Metadata = { title: t.profile.finish };

export default function OnboardingPage() {
  return (
    <div className="mx-auto min-h-dvh max-w-md px-4 pb-12">
      <header className="flex h-16 items-center">
        <Brand />
      </header>
      <main id="content" className="pt-6">
        <Onboarding />
      </main>
    </div>
  );
}
