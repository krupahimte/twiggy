import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { AuthForm } from "../AuthForm";

export const metadata: Metadata = { title: t.auth.signUp };

export default function SignUp() {
  return <AuthForm kind="signup" />;
}
