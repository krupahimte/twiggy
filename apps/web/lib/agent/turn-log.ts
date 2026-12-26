import type {
  AgentCompletionRequest,
  AgentCompletionResponse,
  AgentTurnLogRequest,
} from "@twiggy/schemas";
import { type GenieMessage, textOf } from "./messages.ts";
import type { Did } from "./turn.ts";

export interface Asked {
  body: AgentCompletionRequest;
  answer: AgentCompletionResponse;
}

/** Everything needed to play a spoken turn again. Null if no model ever answered. */
export function turnLog(
  ids: { chat: string; voice: string },
  messages: GenieMessage[],
  asked: Asked[],
  did: Did,
  tookMs: number,
): AgentTurnLogRequest | null {
  const [first, last] = [asked[0], asked.at(-1)];
  const mine = messages.filter(({ role }) => role === "user");
  const said = mine.at(-1);
  if (!first || !last || !said) return null;
  const { temperature, seed, max_tokens } = first.body;
  return {
    session_id: ids.chat,
    turn_index: mine.length - 1,
    voice_session_id: ids.voice,
    user_message: textOf(said),
    system_prompt: first.body.system,
    tool_definitions: first.body.tools,
    llm_model: last.answer.model,
    llm_provider: last.answer.provider,
    llm_params: {
      temperature: temperature ?? null,
      seed: seed ?? null,
      max_tokens: max_tokens ?? null,
      // Another model may have taken over in the middle.
      models: asked.map(({ answer }) => answer.model),
    },
    tool_calls: did.calls,
    final_output: did.text,
    latency_ms: Math.round(tookMs),
  };
}
