import type { Metadata } from "next";
import { Brand } from "@/app/Brand";
import { t } from "@/lib/strings";
import { Join } from "./Join";

export const metadata: Metadata = {
  title: t.group.join.title,
  robots: { index: false },
  // The address is the invitation, so no other site may learn it.
  referrer: "no-referrer",
};

export default async function JoinPage({ params }: { params: Promise<{ shareToken: string }> }) {
  const { shareToken } = await params;
  return (
    <div className="flex min-h-dvh flex-col px-4 pb-12 sm:px-8">
      <header className="flex h-16 items-center">
        <Brand />
      </header>
      <main id="content" className="mx-auto flex w-full max-w-[360px] flex-1 flex-col pt-8">
        <Join token={shareToken} />
      </main>
    </div>
  );
}
