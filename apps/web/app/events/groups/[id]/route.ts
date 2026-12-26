import type { NextRequest } from "next/server";
import { passEvents } from "@/lib/events-proxy";

// The browser comes back after this.
export const maxDuration = 60;

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return passEvents(request, `groups/${encodeURIComponent(id)}`);
}
