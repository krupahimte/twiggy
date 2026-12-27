import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER, PHASE_PRODUCTION_BUILD } from "next/constants";

// Next.js writes inline scripts into its pages, so those must stay allowed. But no page may load
// a script from elsewhere, send anything elsewhere, or be shown inside another website.
const CONTENT = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "media-src 'self' data: blob:",
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const HEADERS = [
  { key: "Content-Security-Policy", value: CONTENT },
  { key: "X-Content-Type-Options", value: "nosniff" },
  // The address of an invitation is its key. "no-referrer" would also empty Origin.
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self)" },
];

export default function config(phase: string): NextConfig {
  // Without it a deployment would quietly look for the API on its own machine.
  if (phase === PHASE_PRODUCTION_BUILD && !process.env.NEXT_PUBLIC_API_BASE) {
    throw new Error("NEXT_PUBLIC_API_BASE is not set");
  }
  return {
    transpilePackages: ["@twiggy/schemas"],
    poweredByHeader: false,
    // Reloading during development needs eval.
    headers: async () =>
      phase === PHASE_DEVELOPMENT_SERVER ? [] : [{ source: "/:path*", headers: HEADERS }],
  };
}
