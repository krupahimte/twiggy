"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ButtonLink } from "@/components/primitives/Button";
import { t } from "@/lib/strings";
import { Message } from "./Message";

/** Long enough to read why, and nobody has to click. */
const REDIRECT_MS = 5000;

export function SessionEnded() {
  const router = useRouter();
  useEffect(() => {
    const timer = setTimeout(() => router.replace("/login"), REDIRECT_MS);
    return () => clearTimeout(timer);
  }, [router]);
  return (
    <div role="alert" className="flex">
      <Message title={t.session.ended} hint={t.session.endedHint}>
        <ButtonLink href="/login" variant="primary">
          {t.auth.logIn}
        </ButtonLink>
      </Message>
    </div>
  );
}
