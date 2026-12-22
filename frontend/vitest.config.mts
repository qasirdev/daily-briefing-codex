import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { tsconfigPaths: true },
  test: {
    environment: "jsdom",
    setupFiles: ["./vitest.setup.ts"],
    include: ["{app,components,lib}/**/*.test.{ts,tsx}"],
    env: {
      TZ: "America/New_York", // not the owner's zone, so a missing time zone shows
      __NEXT_TRAILING_SLASH: "true", // links are written as in the build
    },
  },
});
