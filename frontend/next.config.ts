import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

// The build is plain files that FastAPI serves. In development, `next dev` passes API calls on.
const API = "http://127.0.0.1:8000";

export default function config(phase: string): NextConfig {
  const shared: NextConfig = { reactStrictMode: true, trailingSlash: true };
  if (phase !== PHASE_DEVELOPMENT_SERVER) return { ...shared, output: "export" };
  return {
    ...shared,
    skipTrailingSlashRedirect: true,
    rewrites: async () => [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
  };
}
