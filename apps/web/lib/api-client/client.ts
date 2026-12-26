import {
  type CartItemUpdateRequest,
  CartResponseSchema,
  DishPageSchema,
  type DishResponse,
  GroupInviteResponseSchema,
  type GroupItemAddRequest,
  GroupItemChangeResponseSchema,
  type GroupItemPatchRequest,
  type GroupJoinRequest,
  GroupJoinResponseSchema,
  GroupResponseSchema,
  type LoginRequest,
  MemoriesPurgedResponseSchema,
  MeResponseSchema,
  OrderDetailSchema,
  OrderPageSchema,
  type OrderPlaceRequest,
  OrderPreviewResponseSchema,
  type ProfilePatchRequest,
  ProfileResponseSchema,
  type SignupRequest,
  type SttProvider,
  TokenCreatedResponseSchema,
  type TokenCreateRequest,
  TokenListResponseSchema,
  type TtsProvider,
  UserSummarySchema,
  VoiceConfirmResponseSchema,
  type VoiceEndReason,
  VoicePhrasesResponseSchema,
  VoiceSessionResponseSchema,
  VoiceTranscriptResponseSchema,
} from "@twiggy/schemas";
import { z } from "zod";
import { t } from "@/lib/strings";
import { ApiError, errorFrom, unreachable } from "./errors";

const TIMEOUT_MS = 30_000;
const Nothing = z.undefined();

export function csrfToken(): string {
  return /(?:^|;\s*)twg_csrf=([^;]*)/.exec(document.cookie)?.[1] ?? "";
}

async function send<T>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  answer: z.ZodType<T>,
  body?: unknown,
  extra: Record<string, string> = {},
  keepalive = false,
): Promise<T> {
  const headers = new Headers({ "X-Client-Name": "genie-web", ...extra });
  if (method !== "GET") headers.set("X-CSRF-Token", csrfToken());
  const raw = body instanceof Blob;
  if (raw) headers.set("Content-Type", body.type);
  else if (body !== undefined) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: raw ? body : body === undefined ? undefined : JSON.stringify(body),
      keepalive,
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    throw unreachable();
  }
  if (!response.ok) throw await errorFrom(response);
  const data: unknown =
    response.status === 204 ? undefined : await response.json().catch(() => null);
  const parsed = answer.safeParse(data);
  if (!parsed.success) throw new ApiError(t.errors.unexpected, response.status, null);
  return parsed.data;
}

/** Every address the web app calls. Requests and answers use the shared schemas. */
export const api = {
  signup: (body: SignupRequest) => send("POST", "/auth/signup", UserSummarySchema, body),
  login: (body: LoginRequest) => send("POST", "/auth/login", UserSummarySchema, body),
  logout: () => send("POST", "/auth/logout", Nothing),
  me: () => send("GET", "/me", MeResponseSchema),
  updateProfile: (body: ProfilePatchRequest) =>
    send("PATCH", "/me/profile", ProfileResponseSchema, body),
  forget: () => send("DELETE", "/me/memories", MemoriesPurgedResponseSchema),
  tokens: () => send("GET", "/tokens", TokenListResponseSchema),
  createToken: (body: TokenCreateRequest) =>
    send("POST", "/tokens", TokenCreatedResponseSchema, body),
  revokeToken: (id: string) => send("DELETE", `/tokens/${id}`, Nothing),
  cart: () => send("GET", "/cart", CartResponseSchema),
  changeCartItem: (id: string, body: CartItemUpdateRequest) =>
    send("PATCH", `/cart/items/${id}`, CartResponseSchema, body),
  removeCartItem: (id: string) => send("DELETE", `/cart/items/${id}`, Nothing),
  clearCart: () => send("DELETE", "/cart", Nothing),
  /** The newest order that is still on its way, or null. */
  activeOrder: async () => {
    const query = "status=PLACED,ACCEPTED,PREPARING,OUT_FOR_DELIVERY&limit=1";
    return (await send("GET", `/orders?${query}`, OrderPageSchema)).items[0] ?? null;
  },
  // Trying the same preview again sends the same key, so it can never order twice.
  placeOrder: (body: OrderPlaceRequest) =>
    send("POST", "/orders/place", OrderDetailSchema, body, {
      "X-Idempotency-Key": `web:${body.confirmation_id}`,
    }),

  voicePhrases: () => send("GET", "/voice/phrases", VoicePhrasesResponseSchema),
  startVoice: (stt: SttProvider, tts: TtsProvider) =>
    send("POST", "/voice/sessions", VoiceSessionResponseSchema, {
      stt_provider: stt,
      tts_provider: tts,
    }),
  /** Also when the page is about to go. */
  endVoice: (id: string, reason: VoiceEndReason) =>
    send("POST", `/voice/sessions/${id}/end`, Nothing, { ended_reason: reason }, {}, true),
  confirmVoice: (transcript: string, confirmation: string) =>
    send("POST", "/voice/confirm", VoiceConfirmResponseSchema, {
      transcript,
      pending_confirmation_id: confirmation,
    }),
  transcribe: (sound: Blob) =>
    send("POST", "/voice/stt-fallback", VoiceTranscriptResponseSchema, sound),

  invite: (token: string) =>
    send("GET", `/groups/by-token/${encodeURIComponent(token)}`, GroupInviteResponseSchema),
  joinGroup: (id: string, body: GroupJoinRequest) =>
    send("POST", `/groups/${id}/join`, GroupJoinResponseSchema, body),
  group: (id: string) => send("GET", `/groups/${id}`, GroupResponseSchema),
  /** The whole menu, because it is searched on this page and the API cannot search in it. */
  groupMenu: async (id: string) => {
    const dishes: DishResponse[] = [];
    let cursor: string | null = null;
    do {
      const query: string = cursor ? `&cursor=${encodeURIComponent(cursor)}` : "";
      const page = await send("GET", `/groups/${id}/menu?limit=100${query}`, DishPageSchema);
      dishes.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return dishes;
  },
  addGroupItem: (id: string, body: GroupItemAddRequest) =>
    send("POST", `/groups/${id}/items`, GroupItemChangeResponseSchema, body),
  changeGroupItem: (id: string, item: string, body: GroupItemPatchRequest) =>
    send("PATCH", `/groups/${id}/items/${item}`, GroupItemChangeResponseSchema, body),
  removeGroupItem: (id: string, item: string) =>
    send("DELETE", `/groups/${id}/items/${item}`, Nothing),
  closeGroup: (id: string) => send("POST", `/groups/${id}/close`, GroupResponseSchema),
  revokeGroupLink: (id: string) => send("POST", `/groups/${id}/revoke-link`, Nothing),
  previewGroup: (id: string) => send("POST", `/groups/${id}/preview`, OrderPreviewResponseSchema),
  placeGroup: (id: string, body: OrderPlaceRequest) =>
    send("POST", `/groups/${id}/place`, OrderDetailSchema, body, {
      "X-Idempotency-Key": `web:${body.confirmation_id}`,
    }),
};
