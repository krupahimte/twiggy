// Writes tokens.css, the Tailwind theme, from tokens.json. Run it with: pnpm tokens:generate

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SOURCE = new URL("./tokens.json", import.meta.url);
export const TARGET = new URL("./tokens.css", import.meta.url);

const rem = (px) => `${px / 16}rem`;

// Tailwind reads text and border colors from their own groups, which gives `text-muted`.
function colorName(name) {
  const [, group, rest] = /^(text|border)-(.+)$/.exec(name) ?? [];
  return group ? `--${group}-color-${rest}` : `--color-${name}`;
}

export const read = () => JSON.parse(readFileSync(SOURCE, "utf8"));

export function render({ color, space, radius, shadow, font, motion, breakpoint, z }) {
  const themed = (mode) => [
    ...Object.entries(color).map(([name, value]) => [colorName(name), value[mode]]),
    ...Object.entries(shadow).map(([name, value]) => [`--shadow-${name}`, value[mode]]),
  ];
  const fixed = [
    ["--spacing", rem(space.unit)],
    ...Object.entries(radius).map(([name, px]) => [`--radius-${name}`, `${px}px`]),
    ...Object.entries(font.family).map(([name, list]) => [
      `--font-${name}`,
      list.map((family) => (/^[\w-]+$|^var/.test(family) ? family : `"${family}"`)).join(", "),
    ]),
    ...Object.entries(font.text).flatMap(([name, { size, line, weight }]) => [
      [`--text-${name}`, rem(size)],
      [`--text-${name}--line-height`, line],
      [`--text-${name}--font-weight`, weight],
    ]),
    ...Object.entries(motion.ease).map(([name, curve]) => [`--ease-${name}`, curve]),
    ...Object.entries(motion.duration).map(([name, ms]) => [`--duration-${name}`, `${ms}ms`]),
    ...Object.entries(breakpoint).map(([name, px]) => [`--breakpoint-${name}`, rem(px)]),
    ...Object.entries(z).map(([name, value]) => [`--z-${name}`, value]),
  ];
  // Tailwind's own values go first, so a class that is not one of our tokens does nothing.
  const cleared = ["color", "text", "radius", "shadow", "font", "ease", "breakpoint"];
  const lines = (pairs, indent) =>
    pairs.map(([name, value]) => `${indent}${name}: ${value};`).join("\n");
  return `/* Do not edit. Change tokens.json, then run: pnpm tokens:generate */

@theme static {
${lines(
  cleared.map((name) => [`--${name}-*`, "initial"]),
  "  ",
)}
${lines([...fixed, ...themed("light")], "  ")}
}

@media (prefers-color-scheme: dark) {
  :root {
${lines(themed("dark"), "    ")}
  }
}
`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) writeFileSync(TARGET, render(read()));
