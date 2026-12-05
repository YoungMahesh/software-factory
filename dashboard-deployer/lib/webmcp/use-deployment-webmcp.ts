"use client";

import { useEffect } from "react";
import { getWebMcpModelContext, registerDeploymentTools } from "./register";

/**
 * Exposes the Deployment Dashboard's read-only WebMCP tools when the browser
 * provides the experimental Model Context API. Does nothing otherwise.
 */
export function useDeploymentWebMcp(): void {
  useEffect(() => {
    const modelContext = getWebMcpModelContext();
    if (!modelContext) return;

    const controller = registerDeploymentTools(modelContext);
    return () => controller.abort();
  }, []);
}
