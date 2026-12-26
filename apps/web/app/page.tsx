import { ExampleChat } from "@/components/chat/ExampleChat";
import { ButtonLink } from "@/components/primitives/Button";
import { t } from "@/lib/strings";
import { Brand } from "./Brand";

export default function Landing() {
  return (
    <div className="mx-auto max-w-[720px] px-4 pb-16">
      <header className="flex h-16 items-center justify-between">
        <Brand />
        <ButtonLink href="/login" variant="ghost" className="-mr-4">
          {t.landing.signIn}
        </ButtonLink>
      </header>
      <main id="content" className="pt-12 sm:pt-16">
        <h1 className="text-display text-strong">{t.landing.headline}</h1>
        <p className="mt-3 max-w-[56ch] text-h3 font-normal text-muted">{t.landing.pitch}</p>
        <ButtonLink href="/signup" variant="primary" size="lg" className="mt-6 mb-12">
          {t.landing.start}
        </ButtonLink>
        <ExampleChat />
      </main>
    </div>
  );
}
