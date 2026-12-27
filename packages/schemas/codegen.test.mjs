import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { z } from "zod";
import * as generated from "./typescript/zod.gen.ts";

const spec = JSON.parse(readFileSync(new URL("./build/openapi.json", import.meta.url), "utf8"));
const models = Object.entries(spec.components.schemas);
const schemas = new Map(Object.entries(generated));

// Reduces a JSON Schema to the parts both sides must agree on.
function shape(schema, defs) {
  const out = schema.default === undefined ? {} : { default: schema.default };
  // A field can refer to a type and have a default of its own.
  if (schema.$ref) return { ...shape(defs[schema.$ref.split("/").at(-1)], defs), ...out };
  // `type: ["string", "null"]` and `anyOf` with both types mean the same.
  const options =
    schema.anyOf ??
    schema.oneOf ??
    (Array.isArray(schema.type) &&
      schema.type.map((type) => ({ ...schema, type, default: undefined })));
  if (options) return { ...out, anyOf: options.map((s) => shape(s, defs)) };
  for (const key of ["type", "format", "const", "minLength", "maxLength"]) {
    if (schema[key] !== undefined) out[key] = schema[key];
  }
  if (out.format === "password") delete out.format;
  if (schema.enum) out.enum = schema.enum;
  if (schema.type === "integer") {
    // Zod always states the safe integer range; Pydantic states only limits set by hand.
    if (Math.abs(schema.minimum ?? -Infinity) < Number.MAX_SAFE_INTEGER) out.min = schema.minimum;
    if (Math.abs(schema.maximum ?? Infinity) < Number.MAX_SAFE_INTEGER) out.max = schema.maximum;
  } else if (schema.type === "number") {
    out.min = schema.minimum;
    out.max = schema.maximum;
  }
  if (schema.items) out.items = shape(schema.items, defs);
  if (schema.properties) {
    out.strict = schema.additionalProperties === false;
    out.required = [...(schema.required ?? [])].sort();
    out.properties = Object.fromEntries(
      Object.entries(schema.properties).map(([name, s]) => [name, shape(s, defs)]),
    );
  } else if (typeof schema.additionalProperties === "object") {
    out.values = shape(schema.additionalProperties, defs);
  }
  return out;
}

test("every model has a schema and nothing else is generated", () => {
  const names = models.map(([name]) => `${name}Schema`).sort();
  assert.deepEqual([...schemas.keys()].sort(), names);
});

for (const [name, model] of models) {
  test(`${name} has the same fields and types in Zod`, () => {
    const back = z.toJSONSchema(schemas.get(`${name}Schema`), { io: "input" });
    assert.deepEqual(shape(back, back.$defs ?? {}), shape(model, spec.components.schemas));
  });
}

test("a request with an unknown field is rejected", () => {
  const item = { dish_id: "01890a5d-ac96-774b-bcce-b302099a8057", quantity: 1 };
  assert.ok(generated.CartItemAddRequestSchema.safeParse(item).success);
  assert.ok(!generated.CartItemAddRequestSchema.safeParse({ ...item, price: 1 }).success);
});

test("a response with a new field still parses", () => {
  const session = {
    id: "01890a5d-ac96-774b-bcce-b302099a8057",
    started_at: "2026-12-25T13:30:00Z",
  };
  assert.ok(generated.VoiceSessionResponseSchema.safeParse({ ...session, extra: 1 }).success);
});

test("a patch field can be left out but not sent as null", () => {
  assert.ok(generated.ProfilePatchRequestSchema.safeParse({}).success);
  assert.ok(!generated.ProfilePatchRequestSchema.safeParse({ allergens: null }).success);
});

test("allergens that were not shared stay null", () => {
  const { allergens } = generated.GroupParticipantResponseSchema.shape;
  assert.equal(allergens.parse(null), null);
});

test("a user without a profile has null, never a missing field", () => {
  const user = {
    id: "01890a5d-ac96-774b-bcce-b302099a8057",
    email: "a@b.com",
    created_at: "2026-12-25T13:30:00Z",
  };
  assert.equal(generated.MeResponseSchema.parse({ ...user, profile: null }).profile, null);
  assert.ok(!generated.MeResponseSchema.safeParse(user).success);
});
