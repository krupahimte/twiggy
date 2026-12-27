"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { t } from "@/lib/strings";
import { VOICE_OFFERED } from "@/lib/voice/settings";

const TABS = [
  { href: "/settings/profile", text: t.profile.title },
  ...(VOICE_OFFERED ? [{ href: "/settings/voice", text: t.voice.title }] : []),
  { href: "/settings/tokens", text: t.tokens.title },
];

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const path = usePathname();
  return (
    <div className="mx-auto max-w-[720px] px-4 pb-16 lg:px-6">
      <nav aria-label={t.nav.settingsLabel} className="border-b border-subtle">
        <ul className="flex gap-5">
          {TABS.map(({ href, text }) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={path === href ? "page" : undefined}
                className="-mb-px flex h-14 items-center border-b-2 border-transparent text-muted transition-colors duration-(--duration-fast) hover:text-default aria-[current]:border-(--color-primary) aria-[current]:font-medium aria-[current]:text-strong"
              >
                {text}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {children}
    </div>
  );
}
