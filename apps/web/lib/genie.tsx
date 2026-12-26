"use client";

import { Chat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { createContext, type ReactNode, use, useCallback, useMemo, useState } from "react";
import { type GenieMessage, toolParts } from "@/lib/agent/messages";
import { csrfToken } from "@/lib/api-client/client";
import { errorFrom, unreachable } from "@/lib/api-client/errors";
import { useRecheckSession } from "@/lib/queries";

/** The server reads no more than this, so older messages would only make each request larger. */
const SENT_MESSAGES = 40;

const transport = new DefaultChatTransport<GenieMessage>({
  api: "/api/agent/stream",
  headers: () => ({ "X-CSRF-Token": csrfToken() }),
  prepareSendMessagesRequest: ({ id, messages, body }) => ({
    body: { ...body, chat_id: id, messages: messages.slice(-SENT_MESSAGES) },
  }),
  fetch: async (url, init) => {
    let response: Response;
    try {
      response = await fetch(url, init);
    } catch (error) {
      if (init?.signal?.aborted) throw error;
      throw unreachable();
    }
    if (!response.ok) throw await errorFrom(response);
    return response;
  },
});

interface Genie {
  chat: Chat<GenieMessage>;
  startOver: () => void;
}

const GenieContext = createContext<Genie | null>(null);

/** Holds the conversation, so that it survives a visit to the settings. */
export function GenieProvider({ children }: { children: ReactNode }) {
  const onError = useRecheckSession();
  const start = useCallback(
    () => new Chat<GenieMessage>({ id: crypto.randomUUID(), transport, onError }),
    [onError],
  );
  const [chat, setChat] = useState(start);
  const genie = useMemo(
    () => ({
      chat,
      startOver: () => {
        void chat.stop();
        setChat(start());
      },
    }),
    [chat, start],
  );
  return <GenieContext value={genie}>{children}</GenieContext>;
}

export function useGenie(): Genie {
  const genie = use(GenieContext);
  if (!genie) throw new Error("GenieProvider is missing");
  return genie;
}

/** After an error, a message whose tools have already run must not run them a second time. */
export const canRepeat = (messages: GenieMessage[]): boolean => {
  const last = messages.at(-1);
  return last?.role !== "assistant" || toolParts(last).length === 0;
};
