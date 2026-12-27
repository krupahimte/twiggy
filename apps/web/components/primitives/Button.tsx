import Link from "next/link";
import type { ComponentProps, MouseEvent, ReactNode } from "react";

const VARIANTS = {
  primary: "bg-primary-fill text-on-primary hover:bg-primary-fill-hover",
  secondary: "border border-strong bg-bg text-default hover:bg-surface-2",
  ghost: "text-default hover:bg-surface-2",
  danger: "bg-danger text-on-danger hover:opacity-90",
};
// On phones every size grows to the 44px that a thumb needs.
const SIZES = {
  sm: "h-11 px-3 text-small font-medium sm:h-8",
  md: "h-11 px-4 text-body-strong sm:h-9",
  lg: "h-11 px-5 text-body-strong",
};

interface Look {
  variant?: keyof typeof VARIANTS;
  size?: keyof typeof SIZES;
}

function look({ variant = "secondary", size = "md" }: Look, extra = ""): string {
  return `relative inline-flex shrink-0 items-center justify-center gap-2 rounded-md whitespace-nowrap transition duration-(--duration-fast) active:scale-[.98] aria-disabled:cursor-default aria-disabled:opacity-60 disabled:cursor-default disabled:opacity-50 ${VARIANTS[variant]} ${SIZES[size]} ${extra}`;
}

type ButtonProps = Look & ComponentProps<"button"> & { loading?: boolean };

export function Button({
  variant,
  size,
  loading = false,
  type = "button",
  className,
  onClick,
  children,
  ...rest
}: ButtonProps) {
  // Not `disabled`: that would drop the keyboard focus in the middle of an action.
  const guard = (event: MouseEvent<HTMLButtonElement>) => {
    if (loading) event.preventDefault();
    else onClick?.(event);
  };
  return (
    <button
      {...rest}
      type={type}
      onClick={guard}
      aria-disabled={loading || rest["aria-disabled"]}
      aria-busy={loading || undefined}
      className={look({ variant, size }, className)}
    >
      <span className={`inline-flex items-center gap-2 ${loading ? "opacity-0" : ""}`}>
        {children}
      </span>
      {loading && (
        <span
          aria-hidden="true"
          className="absolute inset-0 flex items-center justify-center gap-1"
        >
          {[0, 150, 300].map((delay) => (
            <span
              key={delay}
              className="size-1.5 animate-[pulse_1s_infinite] rounded-full bg-current"
              style={{ animationDelay: `${delay}ms` }}
            />
          ))}
        </span>
      )}
    </button>
  );
}

export function ButtonLink({
  variant,
  size,
  className,
  ...rest
}: Look & ComponentProps<typeof Link>) {
  return <Link {...rest} className={look({ variant, size }, className as string | undefined)} />;
}

/** A square button that shows only an icon, so it must have a label. */
export function IconButton({
  label,
  children,
  className = "",
  ...rest
}: Omit<ComponentProps<"button">, "aria-label"> & { label: string; children: ReactNode }) {
  return (
    <button
      type="button"
      {...rest}
      aria-label={label}
      className={`inline-flex size-11 shrink-0 items-center justify-center rounded-md text-muted transition duration-(--duration-fast) hover:bg-surface-2 hover:text-default aria-disabled:cursor-default aria-disabled:opacity-40 aria-disabled:hover:bg-transparent sm:size-8 ${className}`}
    >
      {children}
    </button>
  );
}
