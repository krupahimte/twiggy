import type {
  LanguageModelV4,
  LanguageModelV4CallOptions,
  LanguageModelV4Message,
  LanguageModelV4StreamPart,
  LanguageModelV4ToolResultOutput,
} from "@ai-sdk/provider";
import type {
  AgentCompletionRequest,
  AgentCompletionResponse,
  AgentToolCall,
} from "@twiggy/schemas";

const NAME = "twiggy";

export type Ask = (
  body: AgentCompletionRequest,
  signal?: AbortSignal,
) => Promise<AgentCompletionResponse>;

const signatureOf = (options: Record<string, unknown> | undefined): string | null => {
  const ours = options?.[NAME] as { signature?: unknown } | undefined;
  return typeof ours?.signature === "string" ? ours.signature : null;
};

function resultText(output: LanguageModelV4ToolResultOutput): string {
  switch (output.type) {
    case "text":
    case "error-text":
      return output.value;
    case "json":
    case "error-json":
      return JSON.stringify(output.value);
    case "execution-denied":
      return output.reason ?? "Not allowed.";
    case "content":
      return output.value.map((part) => (part.type === "text" ? part.text : "")).join("\n");
  }
}

function toMessages(message: LanguageModelV4Message): AgentCompletionRequest["messages"] {
  switch (message.role) {
    case "system":
      return [];
    case "user": {
      const text = message.content.map((p) => (p.type === "text" ? p.text : "")).join("\n");
      return [{ role: "user", text }];
    }
    case "assistant": {
      const text = message.content.map((p) => (p.type === "text" ? p.text : "")).join("");
      const calls = message.content.flatMap((part): AgentToolCall[] =>
        part.type === "tool-call"
          ? [
              {
                id: part.toolCallId,
                name: part.toolName,
                arguments: (part.input ?? {}) as AgentToolCall["arguments"],
                signature: signatureOf(part.providerOptions),
              },
            ]
          : [],
      );
      return text || calls.length ? [{ role: "assistant", text, tool_calls: calls }] : [];
    }
    case "tool":
      return message.content.flatMap((part) =>
        part.type === "tool-result"
          ? [
              {
                role: "tool" as const,
                call_id: part.toolCallId,
                name: part.toolName,
                content: resultText(part.output),
              },
            ]
          : [],
      );
  }
}

function toRequest(options: LanguageModelV4CallOptions): AgentCompletionRequest {
  const system = options.prompt.flatMap((m) => (m.role === "system" ? [m.content] : []));
  const tools = options.toolChoice?.type === "none" ? [] : (options.tools ?? []);
  return {
    system: system.join("\n\n"),
    messages: options.prompt.flatMap(toMessages),
    tools: tools.flatMap((tool) =>
      tool.type === "function"
        ? [
            {
              name: tool.name,
              description: tool.description ?? "",
              parameters: tool.inputSchema as AgentCompletionRequest["tools"][number]["parameters"],
            },
          ]
        : [],
    ),
    temperature: options.temperature ?? null,
    seed: options.seed ?? null,
    max_tokens: options.maxOutputTokens ?? null,
  };
}

/** Some providers number their calls from zero in every answer, but the chat needs unique IDs. */
function withNewIds(calls: AgentToolCall[], options: LanguageModelV4CallOptions): AgentToolCall[] {
  const seen = new Set(
    options.prompt.flatMap((message) =>
      message.role === "assistant"
        ? message.content.flatMap((part) => (part.type === "tool-call" ? [part.toolCallId] : []))
        : [],
    ),
  );
  return calls.map((call) => {
    const id = seen.has(call.id) || /^call_\d+$/.test(call.id) ? crypto.randomUUID() : call.id;
    seen.add(id);
    return { ...call, id };
  });
}

/** Lets the AI SDK use our own router, which holds the keys, the limits and the fallback. */
export function routerModel(ask: Ask): LanguageModelV4 {
  async function run(options: LanguageModelV4CallOptions) {
    const request = toRequest(options);
    const answer = await ask(request, options.abortSignal);
    // Some models call a tool from memory when they have none. That is no answer, not an error.
    const wanted = request.tools.length ? answer.tool_calls : [];
    const calls = withNewIds(wanted, options).map((call) => ({
      type: "tool-call" as const,
      toolCallId: call.id,
      toolName: call.name,
      input: JSON.stringify(call.arguments),
      ...(call.signature && { providerMetadata: { [NAME]: { signature: call.signature } } }),
    }));
    const unified = calls.length ? "tool-calls" : answer.cut_off ? "length" : "stop";
    return {
      answer,
      calls,
      finishReason: { unified, raw: undefined } as const,
      usage: {
        inputTokens: {
          total: answer.input_tokens,
          noCache: undefined,
          cacheRead: undefined,
          cacheWrite: undefined,
        },
        outputTokens: { total: answer.output_tokens, text: undefined, reasoning: undefined },
      },
    };
  }
  return {
    specificationVersion: "v4",
    provider: NAME,
    modelId: "router",
    supportedUrls: {},
    async doGenerate(options) {
      const { answer, calls, finishReason, usage } = await run(options);
      const text = answer.text ? [{ type: "text" as const, text: answer.text }] : [];
      return { content: [...text, ...calls], finishReason, usage, warnings: [] };
    },
    async doStream(options) {
      const { answer, calls, finishReason, usage } = await run(options);
      const parts: LanguageModelV4StreamPart[] = [{ type: "stream-start", warnings: [] }];
      if (answer.text) {
        parts.push(
          { type: "text-start", id: "text" },
          { type: "text-delta", id: "text", delta: answer.text },
          { type: "text-end", id: "text" },
        );
      }
      parts.push(...calls, { type: "finish", finishReason, usage });
      const stream = new ReadableStream<LanguageModelV4StreamPart>({
        start(controller) {
          for (const part of parts) controller.enqueue(part);
          controller.close();
        },
      });
      return { stream };
    },
  };
}
