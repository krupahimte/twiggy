import type { NextConfig } from "next";
import { PHASE_PRODUCTION_BUILD } from "next/constants";

export default function config(phase: string): NextConfig {
  // Without it a deployment would quietly look for the API on its own machine.
  if (phase === PHASE_PRODUCTION_BUILD && !process.env.NEXT_PUBLIC_API_BASE) {
    throw new Error("NEXT_PUBLIC_API_BASE is not set");
  }
  return { transpilePackages: ["@twiggy/schemas"], poweredByHeader: false };
}
