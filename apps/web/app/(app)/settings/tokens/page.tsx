import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { TokenSettings } from "./TokenSettings";

export const metadata: Metadata = { title: t.tokens.title };

export default function TokensPage() {
  return <TokenSettings />;
}
