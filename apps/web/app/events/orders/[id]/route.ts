import type { NextRequest } from "next/server";
import { API } from "@/lib/agent/backend";
import { proxyHeaders } from "@/lib/proxy";

// The browser comes back after this, and says where it stopped.
export const maxDuration = 60;

const ASKED_WITH = ["accept", "cookie", "last-event-id", "user-agent", "x-real-ip"];
const PASSED_ON = ["content-type", "cache-control", "x-accel-buffering", "set-cookie"];

/**
 * Passes on the live status of an order. The other calls to the API are rewrites, but when the API
 * breaks off a rewritten stream, the browser never hears of it and waits for ever.
 */
export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  // Others, such as Host, are about this connection and not the next one.
  const asked = new Headers();
  for (const name of ASKED_WITH) {
    const value = request.headers.get(name);
    if (value) asked.set(name, value);
  }
  const headers = proxyHeaders(asked, process.env.PROXY_SECRET);
  let answer: Response;
  try {
    answer = await fetch(`${API}/events/orders/${encodeURIComponent(id)}`, {
      headers,
      cache: "no-store",
      redirect: "error",
      signal: request.signal,
    });
  } catch {
    return new Response(null, { status: 502 });
  }
  const passed = new Headers();
  for (const [name, value] of answer.headers) {
    if (PASSED_ON.includes(name)) passed.append(name, value);
  }
  return new Response(answer.body, { status: answer.status, headers: passed });
}
