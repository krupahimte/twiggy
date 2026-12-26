import { setTimeout as wait } from "node:timers/promises";
import type { Ask } from "../../../apps/web/lib/agent/model.ts";

/** Codes that mean "later", and say nothing about Genie. */
const LATER = new Set(["RATE_LIMIT", "UPSTREAM_LLM_EXHAUSTED", "UPSTREAM_LLM_UNAVAILABLE"]);
const RETRIES = 4;
const RETRY_MS = 20_000;

export const codeOf = (error: unknown): string | null => {
  const body = (error as { body?: { error?: { code?: unknown } } } | null)?.body;
  return typeof body?.error?.code === "string" ? body.error.code : null;
};

/**
 * Keeps below the provider's limit per minute, and counts the time that this takes.
 *
 * Without it a run would mostly measure how the free plan refuses calls.
 */
export class Pace {
  waited = 0;
  private free = 0;
  private readonly gap: number;
  private readonly now: () => number;
  private readonly sleep: (ms: number) => Promise<unknown>;

  constructor(
    perMinute: number,
    now: () => number = () => performance.now(),
    sleep: (ms: number) => Promise<unknown> = wait,
  ) {
    this.gap = 60_000 / perMinute;
    this.now = now;
    this.sleep = sleep;
  }

  /** Leaves room for a call that the API makes by itself, as when it reviews an order. */
  reserve() {
    this.free = Math.max(this.free, this.now()) + this.gap;
  }

  private async pause(ms: number) {
    if (ms <= 0) return;
    const start = this.now();
    await this.sleep(ms);
    this.waited += this.now() - start;
  }

  wrap(ask: Ask): Ask {
    return async (body, signal) => {
      for (let attempt = 0; ; attempt++) {
        await this.pause(this.free - this.now());
        this.reserve();
        const start = this.now();
        try {
          return await ask(body, signal);
        } catch (error) {
          if (attempt === RETRIES || !LATER.has(codeOf(error) ?? "")) throw error;
          this.waited += this.now() - start;
          await this.pause(RETRY_MS);
        }
      }
    };
  }
}
