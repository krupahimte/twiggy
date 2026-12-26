import {
  AgentCompletionResponseSchema,
  AgentMemoriesResponseSchema,
  type AgentTurnLogRequest,
  ErrorResponseSchema,
  MeResponseSchema,
  TokenCreatedResponseSchema,
} from "@twiggy/schemas";
import type { z } from "zod";
import { type GenieMessage, textOf } from "./messages.ts";
import type { Ask } from "./model.ts";
import { SAY, TurnError } from "./turn.ts";

export const API = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

// Longer than the API itself tries.
const RECALL_MS = 4_000;

/** The API refused. `response` can be passed on to the browser, which knows the format. */
export class Refused extends TurnError {
  readonly status: number;
  readonly body: unknown;

  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function send<T>(path: string, answer: z.ZodType<T>, init: RequestInit): Promise<T> {
  const response = await fetch(API + path, { cache: "no-store", redirect: "error", ...init });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = ErrorResponseSchema.safeParse(body);
    throw new Refused(error.data?.error.message ?? SAY.failed, response.status, body);
  }
  return answer.parse(body);
}

const json = (method: string, headers: HeadersInit, body?: unknown): RequestInit => ({
  method,
  headers: { ...Object.fromEntries(new Headers(headers)), "content-type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export interface Pass {
  token: string;
  revoke: () => Promise<void>;
}

/**
 * Gets an access token for one message, in the name of whoever sent it.
 *
 * The API checks the visitor's cookie and CSRF token for this, so another website can't make the
 * browser talk to Genie either.
 */
export async function borrowToken(visitor: Headers): Promise<Pass> {
  const headers = {
    cookie: visitor.get("cookie") ?? "",
    "x-csrf-token": visitor.get("x-csrf-token") ?? "",
    "x-client-name": "genie-web",
  };
  const label = `genie-chat-${crypto.randomUUID()}`;
  const { id, token } = await send(
    "/api/v1/tokens",
    TokenCreatedResponseSchema,
    json("POST", headers, { label }),
  );
  return {
    token,
    async revoke() {
      const response = await fetch(`${API}/api/v1/tokens/${id}`, { method: "DELETE", headers });
      if (!response.ok) throw new Error(`token not revoked: HTTP ${response.status}`);
    },
  };
}

export const me = (token: string) =>
  send("/api/v1/me", MeResponseSchema, { headers: { authorization: `Bearer ${token}` } });

const internal = (token: string, body: unknown, secret = process.env.PROXY_SECRET) =>
  json(
    "POST",
    { authorization: `Bearer ${token}`, ...(secret && { "x-proxy-secret": secret }) },
    body,
  );

export const askRouter =
  (token: string): Ask =>
  (body, signal) =>
    send("/internal/agent/complete", AgentCompletionResponseSchema, {
      ...internal(token, body),
      signal,
    });

/** Keeps a spoken turn. The user has their answer already, so a failure is only for us to know. */
export async function keepTurn(token: string, turn: AgentTurnLogRequest): Promise<void> {
  try {
    const init = { ...internal(token, turn), signal: AbortSignal.timeout(RECALL_MS) };
    const response = await fetch(`${API}/internal/agent/turns`, init);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
  } catch (error) {
    console.error("agent_turn_not_kept", String(error));
  }
}

/** The user's past orders that fit how this chat began. Genie also works without them. */
export async function recall(token: string, messages: GenieMessage[]): Promise<string[]> {
  const first = messages.find(({ role }) => role === "user");
  const text = first ? textOf(first).trim() : "";
  if (!text) return [];
  try {
    const init = { ...internal(token, { text }), signal: AbortSignal.timeout(RECALL_MS) };
    return (await send("/internal/agent/memories", AgentMemoriesResponseSchema, init)).memories;
  } catch (error) {
    console.error("agent_recall_failed", String(error));
    return [];
  }
}
