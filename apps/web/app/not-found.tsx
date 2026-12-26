import { ButtonLink } from "@/components/primitives/Button";
import { t } from "@/lib/strings";
import { Message } from "./Message";

export default function NotFound() {
  return (
    <main id="content" className="flex min-h-dvh">
      <Message title={t.errors.notFound} hint={t.errors.notFoundHint}>
        <ButtonLink href="/">{t.errors.home}</ButtonLink>
      </Message>
    </main>
  );
}
