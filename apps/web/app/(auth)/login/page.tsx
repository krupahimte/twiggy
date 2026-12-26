import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { AuthForm } from "../AuthForm";

export const metadata: Metadata = { title: t.auth.logIn };

export default function LogIn() {
  return <AuthForm kind="login" />;
}
