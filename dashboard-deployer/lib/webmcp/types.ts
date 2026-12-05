import type { DeploymentTarget } from "../deployment-controls";

export type { DeploymentTarget };

export type ToolErrorCode =
  | "invalid_input"
  | "unauthenticated"
  | "not_found"
  | "conflict"
  | "not_configured"
  | "rate_limited"
  | "unavailable"
  | "cancelled"
  | "unexpected";

export interface ToolFailure {
  code: ToolErrorCode;
  message: string;
  retryable: boolean;
  hint?: string;
}

export type ToolResult<T> =
  | { ok: true; data: T }
  | { ok: false; error: ToolFailure };

export interface WebMcpToolAnnotations {
  readOnlyHint?: boolean;
  untrustedContentHint?: boolean;
  consequentialHint?: boolean;
  debugging?: boolean;
}

/**
 * The subset of the WebMCP ModelContextTool dictionary this app registers.
 * See https://webmachinelearning.github.io/webmcp/ (draft, December 2026).
 */
export interface WebMcpToolDefinition {
  name: string;
  title?: string;
  description: string;
  inputSchema: Record<string, unknown>;
  outputSchema?: Record<string, unknown>;
  annotations?: WebMcpToolAnnotations;
  execute: (
    input: unknown,
    options: { signal: AbortSignal },
  ) => Promise<ToolResult<unknown>>;
}

export interface WebMcpRegisterOptions {
  exposedTo?: string[];
  signal?: AbortSignal;
}

/**
 * The subset of document.modelContext used for registration. The API is still
 * an early-preview draft, so the app keeps a local structural type instead of
 * augmenting the DOM lib.
 */
export interface WebMcpModelContext {
  registerTool(
    tool: WebMcpToolDefinition,
    options?: WebMcpRegisterOptions,
  ): Promise<void>;
}
