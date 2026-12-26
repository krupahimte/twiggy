// Of no use to the model, and each one costs tokens in every later step.
const LEFT_OUT = new Set(["is_available", "page_size", "updated_at", "lat", "lng"]);

function slim(this: unknown, key: string, value: unknown) {
  if (key === "") return value;
  if (value === null || LEFT_OUT.has(key)) return undefined;
  // Whoever reads a menu knows whose it is. In a cart it is the only hint.
  if (key === "restaurant_id" && Object.hasOwn(this as object, "spice_level")) return undefined;
  return value;
}

/**
 * Marks a tool's answer as outside text. Restaurants write names and descriptions, so anything in
 * here may try to give orders. Without < and >, nothing in it can end the mark early.
 */
export function asData(answer: unknown): string {
  const json = JSON.stringify(answer ?? null, slim);
  return `<data>${json.replaceAll("<", "\\u003c").replaceAll(">", "\\u003e")}</data>`;
}
