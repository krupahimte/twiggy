import { type ErrorCode, ErrorResponseSchema } from "@twiggy/schemas";
import { t } from "@/lib/strings";

const SIGNED_OUT = new Set<ErrorCode>(["AUTH_SESSION_EXPIRED", "AUTH_TOKEN_MISSING"]);

/** `code` is null when the answer did not come from the API at all. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: ErrorCode | null,
    readonly fields: string[] = [],
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }

  get signedOut(): boolean {
    return this.code !== null && SIGNED_OUT.has(this.code);
  }

  /** Nobody could answer, so trying again later makes sense. */
  get unreachable(): boolean {
    return this.status === 0 || this.status >= 500;
  }
}

/** Whether an error while placing an order leaves open if there is one now. */
export const mayHaveOrdered = (error: unknown) =>
  !(error instanceof ApiError) || error.unreachable || error.code === "CONFIRMATION_CONSUMED";

export const unreachable = (status = 0) => new ApiError(t.errors.unreachable, status, null);

function fieldNames(details: Record<string, unknown>): string[] {
  if (!Array.isArray(details.fields)) return [];
  return details.fields.flatMap((entry: { field?: unknown } | null) =>
    typeof entry?.field === "string" ? [entry.field] : [],
  );
}

export async function errorFrom(response: Response): Promise<ApiError> {
  const parsed = ErrorResponseSchema.safeParse(await response.json().catch(() => null));
  if (!parsed.success) return unreachable(response.status);
  // The API writes its messages for people, so they are shown as they are.
  const { code, message, details } = parsed.data.error;
  return new ApiError(message, response.status, code, fieldNames(details), details);
}
