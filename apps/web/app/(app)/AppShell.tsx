"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useState } from "react";
import { Button, IconButton } from "@/components/primitives/Button";
import { Icon, type IconName } from "@/components/primitives/Icon";
import { Sheet } from "@/components/primitives/Modal";
import { ErrorNotice, FieldError } from "@/components/primitives/Notice";
import { ApiError } from "@/lib/api-client/errors";
import { isSignedOut, useMe, useSignOut } from "@/lib/queries";
import { t } from "@/lib/strings";
import { Brand } from "../Brand";
import { SessionEnded } from "../SessionEnded";

const LINKS: { href: string; section: string; text: string; icon: IconName }[] = [
  { href: "/chat", section: "/chat", text: t.nav.chat, icon: "chat" },
  { href: "/settings/profile", section: "/settings", text: t.nav.settings, icon: "settings" },
];

/** The sidebar around every page for signed-in users, and the check that they still are. */
export function AppShell({ children }: { children: ReactNode }) {
  const me = useMe();
  const [menu, setMenu] = useState(false);
  if (isSignedOut(me.error)) {
    return (
      <main id="content" className="flex min-h-dvh items-center justify-center">
        <SessionEnded />
      </main>
    );
  }
  // Set from the first failed attempt on, while more attempts are still running.
  const trouble = me.error ?? me.failureReason;
  return (
    <div className="flex h-dvh flex-col">
      {trouble && (
        <div className="p-2">
          <ErrorNotice
            action={
              <Button size="sm" loading={me.isFetching} onClick={() => void me.refetch()}>
                {t.retry}
              </Button>
            }
          >
            {trouble instanceof ApiError ? trouble.message : t.errors.unexpected}
          </ErrorNotice>
        </div>
      )}
      <div className="grid min-h-0 flex-1 grid-rows-[auto_minmax(0,1fr)] lg:grid-cols-[240px_minmax(0,1fr)] lg:grid-rows-1">
        <header className="flex h-14 items-center gap-1 border-b border-subtle px-2 lg:hidden">
          <IconButton label={t.nav.open} onClick={() => setMenu(true)}>
            <Icon name="menu" className="size-5" />
          </IconButton>
          <Brand href="/chat" />
        </header>
        <header className="hidden border-r border-subtle bg-surface-1 lg:flex">
          <Sidebar email={me.data?.email} />
        </header>
        <Sheet open={menu} onClose={() => setMenu(false)} title={t.nav.title} side="left">
          <Sidebar email={me.data?.email} onNavigate={() => setMenu(false)} />
        </Sheet>
        <main id="content" className="min-h-0 overflow-y-auto">
          {me.data ? children : <PageSkeleton />}
        </main>
      </div>
    </div>
  );
}

function Sidebar({ email, onNavigate }: { email?: string; onNavigate?: () => void }) {
  const path = usePathname();
  const signOut = useSignOut();
  // A full page load, so nothing of this user stays in memory. No session is as good as signed out.
  const leave = () => window.location.assign("/");
  const onSignOut = () =>
    signOut.mutate(undefined, {
      onSuccess: leave,
      onError: (error) => isSignedOut(error) && leave(),
    });
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 p-3">
      <div className="flex h-10 items-center px-2">
        <Brand href="/chat" />
      </div>
      <nav aria-label={t.nav.label} className="flex-1">
        <ul className="grid gap-1">
          {LINKS.map(({ href, section, text, icon }) => {
            const here = path.startsWith(section);
            return (
              <li key={href}>
                <Link
                  href={href}
                  onClick={onNavigate}
                  aria-current={here ? "page" : undefined}
                  className={`flex h-11 items-center gap-2.5 rounded-md px-2 transition-colors duration-(--duration-fast) lg:h-9 ${here ? "bg-surface-2 font-medium text-strong" : "text-default hover:bg-surface-2"}`}
                >
                  <Icon name={icon} />
                  {text}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="grid gap-1 border-t border-subtle pt-3">
        <p className="min-h-5 truncate px-2 text-small text-muted" title={email}>
          {email}
        </p>
        <Button
          variant="ghost"
          size="sm"
          loading={signOut.isPending || signOut.isSuccess}
          onClick={onSignOut}
          className="justify-start px-2"
        >
          <Icon name="signOut" />
          {t.nav.signOut}
        </Button>
        <FieldError>
          {signOut.error &&
            !isSignedOut(signOut.error) &&
            `${t.nav.signOutFailed} ${signOut.error.message}`}
        </FieldError>
      </div>
    </div>
  );
}

function PageSkeleton() {
  return (
    <div aria-hidden="true" className="mx-auto grid max-w-[720px] gap-4 p-6">
      <div className="skeleton h-7 w-40" />
      <div className="skeleton h-4 w-full" />
      <div className="skeleton h-4 w-2/3" />
    </div>
  );
}
