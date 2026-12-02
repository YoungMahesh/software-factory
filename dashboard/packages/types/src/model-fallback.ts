import { z } from "zod";

export const FallbackChoiceSchema = z.object({
  provider: z.string(), instance_id: z.string(), model: z.string(),
  options: z.record(z.string(), z.union([z.string(), z.boolean()])).default({}),
});
export type FallbackChoice = z.infer<typeof FallbackChoiceSchema>;
export const FallbackRequestSchema = z.object({
  mode: z.enum(["default", "off", "custom"]).default("default"),
  sequence: z.array(FallbackChoiceSchema).default([]),
});
export type FallbackRequest = z.infer<typeof FallbackRequestSchema>;
export const FallbackPolicySchema = z.object({
  enabled: z.boolean().default(false),
  rules: z.array(z.object({ provider: z.string(), model: z.string(), sequence: z.array(FallbackChoiceSchema) })).default([]),
});
export type FallbackPolicy = z.infer<typeof FallbackPolicySchema>;
export interface FallbackProvider {
  instance_id: string; provider: string; label: string; enabled: boolean; installed: boolean; ready: boolean;
  models: { slug: string; name: string; capabilities?: { optionDescriptors?: {
    id: string; label: string; type: string; options?: { id: string | boolean; label: string }[];
  }[] } }[];
}
export interface T3Conversation {
  id: string; title: string; projectId: string; status: string; lastErrorClass?: string | null;
  modelSelection: { instanceId: string; model: string; options?: unknown };
  providerInstanceId: string; app_id?: string | null;
  pendingRuntimeRequest?: unknown; blockedOnThreadWait?: boolean;
}
export interface ThreadDiscovery {
  environment_id: string; server_version: string; providers: FallbackProvider[]; threads: T3Conversation[];
}
export interface FallbackStatus {
  worker_stale?: boolean;
  starting_provider?: string;
  starting_model?: string;
  state: {
    enabled: boolean; status: string; reason: string; reset_at?: number; checked_at?: number;
    current: { instanceId: string; model: string };
    history: { at: string; status: string; reason: string; model?: string }[];
  } | null;
  thread?: T3Conversation | null;
  providers?: FallbackProvider[];
  sequence: FallbackChoice[];
  request: FallbackRequest;
  error?: string | null;
}
