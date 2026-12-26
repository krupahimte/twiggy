"use client";

import { SignupRequestSchema } from "@twiggy/schemas";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Input } from "@/components/primitives/Field";
import { ErrorNotice } from "@/components/primitives/Notice";
import { ApiError } from "@/lib/api-client/errors";
import { takeReturnPath } from "@/lib/group/group";
import { useSignIn } from "@/lib/queries";
import { t } from "@/lib/strings";

const FORMS = {
  signup: {
    title: t.auth.signUpTitle,
    submit: t.auth.signUp,
    next: "/onboarding",
    other: { text: t.auth.haveAccount, link: t.auth.logIn, href: "/login" },
  },
  login: {
    title: t.auth.logInTitle,
    submit: t.auth.logIn,
    next: "/chat",
    other: { text: t.auth.noAccount, link: t.auth.signUp, href: "/signup" },
  },
};

type Problems = { email?: string; password?: string };

function check(kind: keyof typeof FORMS, email: string, password: string): Problems {
  const problems: Problems = {};
  if (!SignupRequestSchema.shape.email.safeParse(email).success) {
    problems.email = t.auth.emailInvalid;
  }
  if (!password) problems.password = t.auth.passwordMissing;
  else if (password.length > 128) problems.password = t.auth.passwordLong;
  // An old password may be shorter than today's rules, and only the API can judge it.
  else if (kind === "signup" && password.length < 12) problems.password = t.auth.passwordShort;
  return problems;
}

/** Puts the API's answer next to the field it is about, if there is one. */
function fromApi(error: Error): Problems {
  if (!(error instanceof ApiError)) return {};
  if (error.code === "AUTH_EMAIL_TAKEN" || error.fields[0] === "email") {
    return { email: error.message };
  }
  if (error.code === "AUTH_WEAK_PASSWORD" || error.fields[0] === "password") {
    return { password: error.message };
  }
  return {};
}

export function AuthForm({ kind }: { kind: keyof typeof FORMS }) {
  const form = FORMS[kind];
  const router = useRouter();
  const signIn = useSignIn(kind);
  const [problems, setProblems] = useState<Problems>({});
  const [leaving, setLeaving] = useState(false);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const element = event.currentTarget;
    if (signIn.isPending || leaving) return;
    const data = new FormData(element);
    const email = String(data.get("email")).trim();
    const password = String(data.get("password"));

    const show = (found: Problems) => {
      setProblems(found);
      const first = found.email ? "email" : found.password ? "password" : null;
      if (first) (element.elements.namedItem(first) as HTMLInputElement).focus();
      return first !== null;
    };
    if (show(check(kind, email, password))) return signIn.reset();
    signIn.mutate(
      { email, password },
      {
        onSuccess: () => {
          setLeaving(true);
          router.push((kind === "login" && takeReturnPath()) || form.next);
        },
        onError: (error) => show(fromApi(error)),
      },
    );
  };

  const general = signIn.error && !problems.email && !problems.password;
  return (
    <div className="grid gap-6">
      <h1 className="text-h1 text-strong">{form.title}</h1>
      {/* Without JavaScript the browser would put the password in the address, so never GET. */}
      <form method="post" noValidate onSubmit={submit} className="grid gap-4">
        {general && <ErrorNotice>{signIn.error.message}</ErrorNotice>}
        <Input
          label={t.auth.email}
          name="email"
          type="email"
          autoComplete="email"
          autoCapitalize="none"
          spellCheck={false}
          error={problems.email}
        />
        <Input
          label={t.auth.password}
          name="password"
          type="password"
          autoComplete={kind === "signup" ? "new-password" : "current-password"}
          hint={kind === "signup" && t.auth.passwordHint}
          error={problems.password}
        />
        <Button type="submit" variant="primary" size="lg" loading={signIn.isPending || leaving}>
          {form.submit}
        </Button>
      </form>
      <p className="text-muted">
        {form.other.text}{" "}
        <Link
          href={form.other.href}
          className="font-medium text-primary-ink underline underline-offset-4"
        >
          {form.other.link}
        </Link>
      </p>
    </div>
  );
}
