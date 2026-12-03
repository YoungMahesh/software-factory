import type { NextConfig } from "next";

// No transpilePackages: the factory packages ship compiled JavaScript.
const nextConfig: NextConfig = {
  output: "standalone",
};

export default nextConfig;
