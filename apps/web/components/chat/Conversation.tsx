"use client";

import { GroupCreatedResponseSchema } from "@twiggy/schemas";
import { type ReactNode, useEffect, useRef } from "react";
import { GroupStarted } from "@/components/group/GroupStarted";
import {
  answerOf,
  type GenieMessage,
  outcomeOf,
  type Placed,
  placedIn,
  previewOf,
  SHOW_DISHES,
  START_GROUP,
  type ToolPart,
  toolParts,
} from "@/lib/agent/messages";
import type { DishChoice } from "@/lib/agent/tools";
import { t } from "@/lib/strings";
import { ChatBubble } from "./ChatBubble";
import { DishChoices } from "./DishChoices";
import { GuardrailCard } from "./GuardrailCard";
import { LiveConfirmation } from "./LiveConfirmation";
import { Thinking } from "./Thinking";
import { ToolTrace } from "./ToolTrace";

// These two are about the person who eats. The others are about the order.
const ABOUT_THE_USER = new Set(["GUARDRAIL_DIET", "GUARDRAIL_ALLERGEN"]);

export interface ConversationProps {
  messages: GenieMessage[];
  busy: boolean;
  onSay: (text: string) => void;
  onEdit: () => void;
  onPlaced: (messageId: string, placed: Placed) => void;
  /** Shown below the last message, such as an error. */
  children?: ReactNode;
}

export function Conversation({ children, ...props }: ConversationProps) {
  const { messages, busy } = props;
  const box = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const mine = messages.filter(({ role }) => role === "user").at(-1)?.id;

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new message of one's own always scrolls.
  useEffect(() => {
    following.current = true;
  }, [mine]);
  // Follows the conversation, unless the reader has scrolled up to read something.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs whenever something was added.
  useEffect(() => {
    if (following.current) end.current?.scrollIntoView({ block: "end" });
  }, [messages, busy, children]);

  const last = messages.at(-1);
  const open = busy && last?.role === "assistant" ? last.parts.at(-1) : undefined;
  const toolRuns = open?.type === "dynamic-tool" && !open.state.startsWith("output");
  // The button that was pressed is about to go, and would take the keyboard focus with it.
  const cards = {
    onSay: (text: string) => {
      box.current?.focus({ preventScroll: true });
      props.onSay(text);
    },
    onPlaced: (id: string, placed: Placed) => {
      box.current?.focus({ preventScroll: true });
      props.onPlaced(id, placed);
    },
  };
  return (
    <div
      ref={box}
      tabIndex={-1}
      className="min-h-0 flex-1 overflow-y-auto px-4 lg:px-6"
      onScroll={({ currentTarget }) => {
        following.current =
          currentTarget.scrollHeight - currentTarget.scrollTop - currentTarget.clientHeight < 80;
      }}
    >
      <h1 className="sr-only">{t.chat.title}</h1>
      <div role="log" aria-label={t.chat.log} aria-busy={busy} className="grid gap-4 py-6">
        {messages.map((message) =>
          message.role === "user" ? (
            <ChatBubble key={message.id} from="user">
              <span className="sr-only">{t.chat.you} </span>
              {message.parts.map((part) => part.type === "text" && part.text)}
            </ChatBubble>
          ) : (
            <Reply key={message.id} message={message} {...props} {...cards} />
          ),
        )}
        {busy && !toolRuns && <Thinking key={last?.parts.length} />}
      </div>
      {children}
      <div ref={end} className="h-px" />
    </div>
  );
}

function Reply({ message, ...props }: { message: GenieMessage } & ConversationProps) {
  const { messages, busy } = props;
  const isLast = messages.at(-1) === message;
  const shown: ReactNode[] = [];
  let tools: ToolPart[] = [];
  // Tools used one after the other stand together, whatever invisible parts are between them.
  const closeTrace = () => {
    if (!tools.length) return;
    shown.push(
      <div key={`trace-${shown.length}`} className="grid min-w-0 gap-1">
        {tools.map((part) => (
          <ToolTrace
            key={part.toolCallId}
            part={part}
            ms={message.metadata?.ms?.[part.toolCallId]}
            turnOver={!busy || !isLast}
          />
        ))}
      </div>,
    );
    tools = [];
  };
  for (const part of message.parts) {
    if (part.type === "text" && part.text.trim()) {
      closeTrace();
      shown.push(
        <ChatBubble key={`text-${shown.length}`} from="agent">
          <span className="sr-only">{t.chat.genie} </span>
          <span className="whitespace-pre-wrap">{part.text.trim()}</span>
        </ChatBubble>,
      );
    }
    if (part.type !== "dynamic-tool") continue;
    tools.push(part);
    const card = (
      <ToolCard key={`card-${part.toolCallId}`} part={part} message={message} {...props} />
    );
    if (hasCard(part)) {
      closeTrace();
      shown.push(card);
    }
  }
  closeTrace();
  return <div className="grid min-w-0 gap-3">{shown}</div>;
}

function blockIn(part: ToolPart): string | null {
  if (part.state !== "output-available") return null;
  const outcome = outcomeOf(part.output);
  if (outcome.ok || !outcome.code || !ABOUT_THE_USER.has(outcome.code)) return null;
  return outcome.message;
}

const startedGroup = (part: ToolPart) =>
  part.toolName === START_GROUP
    ? (GroupCreatedResponseSchema.safeParse(answerOf(part)).data ?? null)
    : null;

const hasCard = (part: ToolPart) =>
  blockIn(part) !== null ||
  previewOf(part) !== null ||
  startedGroup(part) !== null ||
  (part.toolName === SHOW_DISHES && answerOf(part) !== null);

function ToolCard({
  part,
  message,
  messages,
  busy,
  onSay,
  onEdit,
  onPlaced,
}: { part: ToolPart; message: GenieMessage } & ConversationProps) {
  const now = !busy && messages.at(-1) === message;
  const block = blockIn(part);
  if (block !== null) {
    return (
      <GuardrailCard reason={block} onSuggest={now ? () => onSay(t.block.suggest) : undefined} />
    );
  }
  const made = startedGroup(part);
  if (made) return <GroupStarted made={made} />;
  const preview = previewOf(part);
  if (preview) {
    const previews = messages.flatMap(toolParts).filter((one) => previewOf(one));
    const { confirmation_id: id } = preview;
    return (
      <LiveConfirmation
        preview={preview}
        placed={placedIn(messages).some((one) => one.confirmation_id === id)}
        replaced={previews.at(-1) !== part}
        busy={busy}
        onPlaced={(placed) => onPlaced(message.id, placed)}
        onEdit={onEdit}
        onAgain={() => onSay(t.chat.askPreview)}
      />
    );
  }
  const { message: text, dishes } = (answerOf(part) ?? {}) as {
    message: string;
    dishes: DishChoice[];
  };
  return (
    <div className="mr-auto w-full max-w-[560px] rounded-lg border border-subtle bg-surface-1 px-4 py-3">
      <DishChoices message={text} dishes={dishes} onPick={now ? onSay : undefined} />
    </div>
  );
}
