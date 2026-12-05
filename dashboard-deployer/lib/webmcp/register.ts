import { buildDeploymentTools } from "./tools";
import type { WebMcpModelContext, WebMcpToolDefinition } from "./types";

export function getWebMcpModelContext(
  doc: Document | undefined = typeof document === "undefined"
    ? undefined
    : document,
  nav: Navigator | undefined = typeof navigator === "undefined"
    ? undefined
    : navigator,
): WebMcpModelContext | null {
  const fromDocument = (
    doc as unknown as { modelContext?: WebMcpModelContext } | undefined
  )?.modelContext;
  if (fromDocument) return fromDocument;

  // Chrome 150-151 exposed the API on navigator; current drafts use Document.
  const fromNavigator = (
    nav as unknown as { modelContext?: WebMcpModelContext } | undefined
  )?.modelContext;
  return fromNavigator ?? null;
}

/**
 * Registers the read-only deployment tools with the page's model context.
 * The returned controller unregisters them when aborted.
 */
export function registerDeploymentTools(
  modelContext: WebMcpModelContext,
  tools: WebMcpToolDefinition[] = buildDeploymentTools(),
): AbortController {
  const controller = new AbortController();

  for (const tool of tools) {
    try {
      const registration = modelContext.registerTool(tool, {
        exposedTo: [],
        signal: controller.signal,
      });
      void Promise.resolve(registration).catch((error: unknown) => {
        if (!controller.signal.aborted) {
          console.error(`[webmcp] Failed to register ${tool.name}.`, error);
        }
      });
    } catch (error) {
      if (!controller.signal.aborted) {
        console.error(`[webmcp] Failed to register ${tool.name}.`, error);
      }
    }
  }

  return controller;
}
