import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { t } from "@/lib/strings";

/** A dish that the user's diet or allergies rule out. Never a toast: this is about safety. */
export function GuardrailCard({
  reason,
  title = t.block.title,
  action = t.block.suggest,
  onSuggest,
}: {
  reason: string;
  title?: string;
  action?: string;
  onSuggest?: () => void;
}) {
  return (
    <div role="alert" className="flex gap-3 rounded-lg bg-danger-muted p-4">
      <Icon name="shield" className="size-5 text-danger" />
      <div className="grid min-w-0 flex-1 justify-items-start gap-1">
        <p className="text-body-strong text-strong">{title}</p>
        <p>{reason}</p>
        {onSuggest && (
          <Button size="sm" className="mt-2" onClick={onSuggest}>
            {action}
          </Button>
        )}
      </div>
    </div>
  );
}
