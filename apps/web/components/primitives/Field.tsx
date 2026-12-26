import type { ComponentProps, ReactNode } from "react";
import { useId } from "react";
import { FieldError } from "./Notice";

interface Common {
  label: string;
  hint?: ReactNode;
  error?: string | null;
}

interface ControlProps {
  id: string;
  "aria-describedby": string | undefined;
  "aria-invalid": boolean | undefined;
}

/** A label, a control, and what a screen reader should read along with it. */
function Field({
  label,
  hint,
  error,
  children,
}: Common & { children: (props: ControlProps) => ReactNode }) {
  const id = useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ");
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-body-strong">
        {label}
      </label>
      {children({
        id,
        "aria-describedby": described || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {hint && (
        <p id={`${id}-hint`} className="text-small text-muted">
          {hint}
        </p>
      )}
      <FieldError id={`${id}-error`}>{error}</FieldError>
    </div>
  );
}

export function Input({ label, hint, error, ...rest }: Common & ComponentProps<"input">) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(control) => <input {...rest} {...control} className="field h-11" />}
    </Field>
  );
}

export function Textarea({ label, hint, error, ...rest }: Common & ComponentProps<"textarea">) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(control) => <textarea rows={3} {...rest} {...control} className="field py-2.5" />}
    </Field>
  );
}

export function Select({ label, hint, error, ...rest }: Common & ComponentProps<"select">) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(control) => <select {...rest} {...control} className="field h-11" />}
    </Field>
  );
}
