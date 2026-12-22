import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import { defineConfig, globalIgnores } from "eslint/config";

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      // Everything on the page may come from a calendar or a model: it is shown as text only.
      "react/no-danger": "error",
    },
  },
  globalIgnores([".next/**", "out/**", "test-results/**", "next-env.d.ts"]),
]);
