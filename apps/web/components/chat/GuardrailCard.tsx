import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { t } from "@/lib/strings";

/** A dish that the user's diet or allergies rule out. Never a toast: this is about safety. */
export function GuardrailCard({ reason, onSuggest }: { reason: string; onSuggest?: () => void }) {
  return (
    <div role="alert" className="flex gap-3 rounded-lg bg-danger-muted p-4">
      <Icon name="shield" className="size-5 text-danger" />
      <div className="grid min-w-0 flex-1 justify-items-start gap-1">
        <p className="text-body-strong text-strong">{t.block.title}</p>
        <p>{reason}</p>
        {onSuggest && (
          <Button size="sm" className="mt-2" onClick={onSuggest}>
            {t.block.suggest}
          </Button>
        )}
      </div>
    </div>
  );
}
