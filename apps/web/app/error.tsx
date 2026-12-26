"use client";

import { Button } from "@/components/primitives/Button";
import { t } from "@/lib/strings";
import { Message } from "./Message";

export default function PageError({ reset }: { reset: () => void }) {
  return (
    <main id="content" role="alert" className="flex min-h-dvh">
      <Message title={t.errors.crashed} hint={t.errors.crashedHint}>
        <Button onClick={reset}>{t.retry}</Button>
      </Message>
    </main>
  );
}
