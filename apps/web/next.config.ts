import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Standalone server bundle for the Docker image: `next build` emits
  // .next/standalone/server.js with a pruned node_modules (see apps/web/Dockerfile).
  output: "standalone",
  typescript: {
    // We run `tsc --noEmit` separately in CI; keep build strict.
    ignoreBuildErrors: false,
  },
  eslint: {
    // Lint is a separate CI step; do not fail production builds on lint.
    ignoreDuringBuilds: true,
  },
};

export default nextConfig;
