import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { read, render, TARGET } from "./tokens.mjs";

const tokens = read();

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const part = Number.parseInt(hex.slice(at, at + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a, b) {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

// WCAG 2.2 AA: 4.5 for text, 3 for icons and focus rings.
const PAIRS = [
  ...["bg", "surface-1", "surface-2"].flatMap((under) => [
    ["text-muted", under, 4.5],
    ["text-default", under, 4.5],
    ["text-strong", under, 4.5],
    ["primary", under, 3],
  ]),
  ...["bg", "surface-1"].flatMap((under) => [
    ["primary-ink", under, 4.5],
    ["danger", under, 4.5],
    ["success", under, 4.5],
    ["info", under, 4.5],
    ["warning", under, 3],
    ["nonveg", under, 3],
    ["jain", under, 3],
  ]),
  ["text-default", "primary-muted", 4.5],
  ["primary-ink", "primary-muted", 4.5],
  ["text-default", "danger-muted", 4.5],
  ["danger", "danger-muted", 4.5],
  ["on-primary", "primary-fill", 4.5],
  ["on-primary", "primary-fill-hover", 4.5],
  ["on-danger", "danger", 4.5],
  ...Array.from({ length: 10 }, (_, i) => `participant-${i + 1}`).flatMap((color) => [
    [color, "bg", 3],
    [color, "surface-1", 3],
    // The initials of a name.
    ["bg", color, 4.5],
  ]),
];

test("the committed stylesheet matches the source", () => {
  assert.equal(readFileSync(TARGET, "utf8"), render(tokens));
});

for (const mode of ["light", "dark"]) {
  for (const [over, under, least] of PAIRS) {
    test(`${mode}: ${over} is readable on ${under}`, () => {
      const ratio = contrast(tokens.color[over][mode], tokens.color[under][mode]);
      assert.ok(ratio >= least, `${ratio.toFixed(2)} is below ${least}`);
    });
  }
}
