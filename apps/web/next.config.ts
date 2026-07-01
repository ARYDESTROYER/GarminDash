import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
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
