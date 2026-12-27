import type { Metadata } from "next";
import { t } from "@/lib/strings";

export const metadata: Metadata = { title: t.voice.title };

/** The layout shows the chat, with voice mode over it. */
export default function VoicePage() {
  return null;
}
