import type { z } from "zod";
import { extractApiError } from "../deploy-types";
import type { ToolErrorCode, ToolFailure, ToolResult } from "./types";

export class ToolExecutionError extends Error {
  readonly code: ToolErrorCode;
  readonly retryable: boolean;
  readonly hint?: string;

  constructor(
    code: ToolErrorCode,
    message: string,
    retryable = false,
    hint?: string,
  ) {
    super(message);
    this.name = "ToolExecutionError";
    this.code = code;
    this.retryable = retryable;
    this.hint = hint;
  }
}

export function ok<T>(data: T): ToolResult<T> {
  return { ok: true, data };
}

export function fail(error: ToolFailure): ToolResult<never> {
  return { ok: false, error };
}

export function invalidInputFailure(error: z.ZodError): ToolFailure {
  const details = error.issues
    .map((issue) => {
      const path = issue.path.length > 0 ? issue.path.join(".") : "input";
      return `${path}: ${issue.message}`;
    })
    .join("; ");
  return {
    code: "invalid_input",
    message: details ? `Invalid tool input: ${details}` : "Invalid tool input.",
    retryable: false,
  };
}

export function failureFromError(error: unknown): ToolFailure {
  if (error instanceof ToolExecutionError) {
    return {
      code: error.code,
      message: error.message,
      retryable: error.retryable,
      ...(error.hint ? { hint: error.hint } : {}),
    };
  }
  if (error instanceof DOMException && error.name === "AbortError") {
    return {
      code: "cancelled",
      message: "The tool call was cancelled.",
      retryable: false,
    };
  }
  return {
    code: "unexpected",
    message: error instanceof Error ? error.message : String(error),
    retryable: false,
  };
}

export function errorForStatus(status: number, message: string): ToolExecutionError {
  if (status === 400) {
    return new ToolExecutionError("invalid_input", message, false);
  }
  if (status === 401 || status === 403) {
    return new ToolExecutionError(
      "unauthenticated",
      message,
      false,
      "Reload the dashboard and sign in again.",
    );
  }
  if (status === 404) {
    return new ToolExecutionError("not_found", message, false);
  }
  if (status === 409) {
    return new ToolExecutionError("conflict", message, false);
  }
  if (status === 429) {
    return new ToolExecutionError(
      "rate_limited",
      message,
      true,
      "Wait before retrying.",
    );
  }
  if (/not configured|must be configured/i.test(message)) {
    return new ToolExecutionError("not_configured", message, false);
  }
  if (status >= 500) {
    return new ToolExecutionError("unavailable", message, true);
  }
  return new ToolExecutionError("unexpected", message, false);
}

export async function fetchJson(
  path: string,
  signal: AbortSignal,
  fetchImpl: typeof fetch = fetch,
): Promise<unknown> {
  let response: Response;
  try {
    response = await fetchImpl(path, {
      cache: "no-store",
      headers: { Accept: "application/json" },
      signal,
    });
  } catch (error) {
    if (signal.aborted) {
      throw new ToolExecutionError("cancelled", "The tool call was cancelled.", false);
    }
    const message = error instanceof Error ? error.message : String(error);
    throw new ToolExecutionError(
      "unavailable",
      `Failed to reach the dashboard API: ${message}`,
      true,
    );
  }

  if (!response.ok) {
    throw errorForStatus(response.status, await extractApiError(response));
  }

  try {
    return await response.json();
  } catch {
    throw new ToolExecutionError(
      "unexpected",
      "The dashboard API returned invalid JSON.",
      false,
    );
  }
}
