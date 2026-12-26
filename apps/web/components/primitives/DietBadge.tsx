import type { Diet } from "@twiggy/schemas";
import type { ReactNode } from "react";
import { t } from "@/lib/strings";

// Each diet has its own shape, so nobody has to tell the colors apart.
const MARKS: Record<Diet, { color: string; shape: ReactNode }> = {
  veg: { color: "text-success", shape: <Framed path="M3.5 3.5h5v5h-5Z" /> },
  // The triangle is India's official mark for food that is not vegetarian.
  nonveg: { color: "text-nonveg", shape: <Framed path="M6 3l3 5.5H3Z" /> },
  jain: {
    color: "text-jain",
    shape: <path d="M2 10C1.5 5 4.5 1.5 10.5 1.5 10.5 7.5 7 10.5 2 10Zm0 0 4.5-4.5" />,
  },
  eggetarian: { color: "text-warning", shape: <ellipse cx="6" cy="6" rx="3.75" ry="5" /> },
};

function Framed({ path }: { path: string }) {
  return (
    <>
      <rect x=".75" y=".75" width="10.5" height="10.5" rx="1" />
      <path d={path} fill="currentColor" stroke="none" />
    </>
  );
}

export function DietBadge({ diet }: { diet: Diet }) {
  const { color, shape } = MARKS[diet];
  return (
    <svg
      role="img"
      aria-label={t.diets[diet].name}
      viewBox="0 0 12 12"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinejoin="round"
      className={`size-3 shrink-0 ${color}`}
    >
      {shape}
    </svg>
  );
}
