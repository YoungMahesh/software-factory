import type { NextConfig } from "next";
import { loadWorkspaceEnv } from "./lib/env";

loadWorkspaceEnv();

const nextConfig: NextConfig = {
  output: "standalone",
  transpilePackages: ["@dashboard/types"],
  // A Test Run's prepared build names its own directory inside the app so it never replaces the `.next` of a dev server (ADR 0187).
  distDir: process.env.FACTORY_DASHBOARD_DIST_DIR || ".next",
};

export default nextConfig;
