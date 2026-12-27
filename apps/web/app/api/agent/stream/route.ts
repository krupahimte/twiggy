import { createUIMessageStreamResponse, safeValidateUIMessages } from "ai";
import { after } from "next/server";
import { z } from "zod";
import { askRouter, borrowToken, keepTurn, me, Refused, recall } from "@/lib/agent/backend";
import { openShop } from "@/lib/agent/mcp-client";
import { type GenieMessage, textOf } from "@/lib/agent/messages";
import { routerModel } from "@/lib/agent/model";
import { runTurn } from "@/lib/agent/turn";
import { type Asked, turnLog } from "@/lib/agent/turn-log";

// The turn itself stops after 45 seconds.
export const maxDuration = 60;

const MAX_BODY = 4_000_000;
const MAX_TEXT = 2_000;
const BodySchema = z.object({
  messages: z.array(z.unknown()).min(1),
  chat_id: z.uuid().optional(),
  /** Set if the message was spoken. */
  voice_session_id: z.uuid().optional(),
});

function problem(status: number, code: string, message: string): Response {
  const error = { code, message, details: {}, request_id: crypto.randomUUID() };
  return Response.json({ error }, { status });
}

interface Received {
  messages: GenieMessage[];
  voice: { chat: string; voice: string } | null;
}

async function read(request: Request): Promise<Received | Response> {
  const text = await request.text();
  if (text.length > MAX_BODY) {
    return problem(422, "VALIDATION_OUT_OF_RANGE", "This chat got too long. Start a new one.");
  }
  const malformed = () => problem(400, "VALIDATION_MALFORMED_JSON", "This message can't be read.");
  let body: z.infer<typeof BodySchema>;
  try {
    body = BodySchema.parse(JSON.parse(text));
  } catch {
    return malformed();
  }
  const found = await safeValidateUIMessages<GenieMessage>({ messages: body.messages });
  if (!found.success) return malformed();
  const last = found.data.at(-1);
  // System messages are ours alone to write.
  if (last?.role !== "user" || found.data.some(({ role }) => role === "system")) return malformed();
  const length = textOf(last).length;
  if (length < 1 || length > MAX_TEXT) {
    const limit = `Write between 1 and ${MAX_TEXT} characters.`;
    return problem(422, "VALIDATION_OUT_OF_RANGE", limit);
  }
  const { chat_id: chat, voice_session_id: voice } = body;
  if (voice && !chat) return malformed();
  return { messages: found.data, voice: chat && voice ? { chat, voice } : null };
}

export async function POST(request: Request): Promise<Response> {
  const received = await read(request);
  if (received instanceof Response) return received;
  const { messages, voice } = received;

  const cleanups: (() => Promise<unknown>)[] = [];
  const cleanUp = async () => {
    for (const result of await Promise.allSettled(cleanups.splice(0).map((run) => run()))) {
      if (result.status === "rejected")
        console.error("agent_cleanup_failed", String(result.reason));
    }
  };
  try {
    const pass = await borrowToken(request.headers);
    cleanups.push(pass.revoke);
    const opening = openShop(pass.token);
    // Closed also if it opens only after something else has failed.
    cleanups.unshift(() =>
      opening.then(
        (client) => client.close(),
        () => {},
      ),
    );
    const [{ profile }, memories, shop] = await Promise.all([
      me(pass.token),
      recall(pass.token, messages),
      opening.then((client) => client.tools()),
    ]);
    if (!profile) {
      await cleanUp();
      return problem(403, "AUTH_PROFILE_REQUIRED", "Finish your profile before you order.");
    }
    let done = () => {};
    // Keeps the server alive until the token is revoked, also if the visitor leaves.
    after(new Promise<void>((resolve) => (done = resolve)));
    const ask = askRouter(pass.token);
    const asked: Asked[] = [];
    const start = performance.now();
    const stream = runTurn({
      model: routerModel(async (body, signal) => {
        const answer = await ask(body, signal);
        asked.push({ body, answer });
        return answer;
      }),
      spoken: voice !== null,
      shop,
      profile,
      memories,
      messages,
      signal: request.signal,
      onDone: async (did) => {
        // Last, because it needs the token that the clean-up takes away.
        const log = voice && turnLog(voice, messages, asked, did, performance.now() - start);
        try {
          if (log) await keepTurn(pass.token, log);
        } finally {
          await cleanUp().finally(done);
        }
      },
    });
    return createUIMessageStreamResponse({ stream });
  } catch (error) {
    await cleanUp();
    if (error instanceof Refused && error.body) {
      return Response.json(error.body, { status: error.status });
    }
    console.error("agent_failed", String(error));
    return problem(502, "INTERNAL", "We can't reach Genie right now. Try again in a minute.");
  }
}
