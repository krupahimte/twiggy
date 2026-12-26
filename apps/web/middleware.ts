import { type NextRequest, NextResponse } from "next/server";
import { proxyHeaders } from "@/lib/proxy";

const API = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/v1/") || pathname.startsWith("/events/")) {
    const headers = proxyHeaders(request.headers, process.env.PROXY_SECRET);
    return NextResponse.rewrite(new URL(pathname + search, API), { request: { headers } });
  }
  // Only saves a detour. Whether the session is still valid is for the API to say.
  if (!request.cookies.has("twg_session")) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/api/v1/:path*", "/events/:path*", "/chat/:path*", "/settings/:path*", "/onboarding"],
};
