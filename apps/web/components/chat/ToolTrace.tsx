import { Icon, type IconName } from "@/components/primitives/Icon";
import { outcomeOf, type ToolPart } from "@/lib/agent/messages";
import { inputSummary, outputSummary, type ToolState, toolState } from "@/lib/agent/summary";
import { t } from "@/lib/strings";

const ICONS: Record<string, IconName> = {
  search_restaurants: "search",
  get_menu: "list",
  show_dishes: "list",
  track_order: "clock",
  start_group_order: "group",
  view_group_order: "group",
};
const DOTS: Record<ToolState, string> = {
  running: "animate-[pulse_1s_infinite] bg-info",
  done: "bg-success",
  refused: "bg-danger",
  stopped: "border border-strong",
};

/** One tool that Genie used. Closed it is a single line, open it shows exactly what was sent. */
export function ToolTrace({
  part,
  ms,
  turnOver,
}: {
  part: ToolPart;
  ms?: number;
  turnOver: boolean;
}) {
  const state = toolState(part, turnOver);
  const summary = inputSummary(part.input);
  const result =
    part.state === "output-available"
      ? outputSummary(part.toolName, outcomeOf(part.output))
      : part.state === "output-error"
        ? part.errorText
        : null;
  return (
    <details className="group min-w-0 rounded-md border border-subtle bg-surface-1 text-small">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-md px-3 hover:bg-surface-2 sm:min-h-9 [&::-webkit-details-marker]:hidden">
        <Icon name={ICONS[part.toolName] ?? "cart"} className="size-4 text-muted" />
        <span className="shrink-0 font-medium">
          {t.trace.names[part.toolName] ?? part.toolName}
        </span>
        <span className="min-w-0 flex-1 truncate text-muted">{summary}</span>
        <span className="sr-only">{t.trace.states[state]}</span>
        <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${DOTS[state]}`} />
        {ms !== undefined && (
          <span className="shrink-0 text-muted tabular-nums">{t.trace.ms(ms)}</span>
        )}
        <Icon
          name="chevron"
          className="size-3.5 text-muted transition-transform duration-(--duration-fast) group-open:rotate-90"
        />
      </summary>
      <dl className="grid gap-2 border-t border-subtle px-3 py-2.5">
        <div>
          <dt className="text-muted">{t.trace.tool}</dt>
          <dd className="font-mono text-mono">{part.toolName}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted">{t.trace.input}</dt>
          <dd>
            <pre className="max-h-60 overflow-y-auto font-mono text-mono break-words whitespace-pre-wrap">
              {JSON.stringify(part.input ?? {}, null, 2)}
            </pre>
          </dd>
        </div>
        <div>
          <dt className="text-muted">{t.trace.output}</dt>
          <dd className="break-words">
            {result ?? (state === "stopped" ? t.trace.noAnswer : t.trace.states[state])}
          </dd>
        </div>
      </dl>
    </details>
  );
}
