import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { VoiceSettings } from "./VoiceSettings";

export const metadata: Metadata = { title: t.voice.title };

export default function VoicePage() {
  return <VoiceSettings />;
}
