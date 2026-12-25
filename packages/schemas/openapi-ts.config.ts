import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
  input: "./build/openapi.json",
  output: {
    path: "./typescript",
    header: () => ["// Do not edit. Change the Python models, then run: pnpm schemas:generate"],
    postProcess: ["biome:check"],
  },
  // Otherwise write-only fields, such as passwords, move to a second copy of the schema.
  parser: { transforms: { readWrite: false } },
  plugins: [
    {
      name: "zod",
      compatibilityVersion: 4,
      includeInEntry: true,
      requests: false,
      responses: false,
      definitions: {
        case: "PascalCase",
        name: "{{name}}Schema",
        types: { infer: { enabled: true, case: "PascalCase", name: "{{name}}" } },
      },
      $resolvers: {
        // 0.99.0 ignores additionalProperties: false, so unknown fields would pass.
        object(ctx) {
          const extra = ctx.schema.additionalProperties;
          if (extra !== false && extra?.type !== "never") return undefined;
          return ctx.$(ctx.plugin.imports.z).attr("strictObject").call(ctx.nodes.shape(ctx));
        },
      },
    },
  ],
});
