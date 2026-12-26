import {
  type CartItemUpdateRequest,
  CartResponseSchema,
  type LoginRequest,
  MemoriesPurgedResponseSchema,
  MeResponseSchema,
  OrderDetailSchema,
  OrderPageSchema,
  type OrderPlaceRequest,
  type ProfilePatchRequest,
  ProfileResponseSchema,
  type SignupRequest,
  TokenCreatedResponseSchema,
  type TokenCreateRequest,
  TokenListResponseSchema,
  UserSummarySchema,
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
): Promise<T> {
  const headers = new Headers({ "X-Client-Name": "genie-web", ...extra });
  if (method !== "GET") headers.set("X-CSRF-Token", csrfToken());
  if (body !== undefined) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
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
};
