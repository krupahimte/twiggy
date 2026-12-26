import { ButtonLink } from "@/components/primitives/Button";
import { t } from "@/lib/strings";
import { Message } from "../Message";

export function UnfinishedProfile() {
  return (
    <Message title={t.profile.unfinished} hint={t.profile.unfinishedHint}>
      <ButtonLink href="/onboarding" variant="primary">
        {t.profile.finish}
      </ButtonLink>
    </Message>
  );
}
