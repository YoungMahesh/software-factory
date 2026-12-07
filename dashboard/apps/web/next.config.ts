import type { NextConfig } from "next";
import { loadWorkspaceEnv } from "./lib/env";

loadWorkspaceEnv();

const nextConfig: NextConfig = {
  output: "standalone",
  transpilePackages: ["@dashboard/types"],
};

export default nextConfig;
