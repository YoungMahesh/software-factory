import { z } from "zod";

export const DecisionKindSchema = z.enum([
  "project-feature-adoption",
  "absorption-proposal",
  "host-key-pin",
  "credential-refresh",
  "verification-risk",
  "deploy-approval",
]);
export type DecisionKind = z.infer<typeof DecisionKindSchema>;

export const DecisionStateSchema = z.enum(["pending", "approved", "declined"]);
export type DecisionState = z.infer<typeof DecisionStateSchema>;

export const DecisionEvidenceSchema = z.object({
  label: z.string(),
  detail: z.string().nullable().optional(),
  url: z.string().nullable().optional(),
});
export type DecisionEvidence = z.infer<typeof DecisionEvidenceSchema>;

export const DecisionLeakCheckSchema = z.object({
  passed: z.boolean(),
  refusals: z.array(z.string()).optional().default([]),
  warnings: z.array(z.string()).optional().default([]),
  notes: z.array(z.string()).optional().default([]),
});
export type DecisionLeakCheck = z.infer<typeof DecisionLeakCheckSchema>;

export const DecisionSchema = z.object({
  id: z.string(),
  kind: DecisionKindSchema,
  subject: z.string(),
  repo: z.string().nullable().optional(),
  title: z.string(),
  exact_text: z.string(),
  sha256: z.string(),
  sha256_valid: z.boolean().optional().default(true),
  who_may_answer: z.string(),
  state: DecisionStateSchema,
  created_at: z.string(),
  answered_at: z.string().nullable().optional(),
  answered_by: z.string().nullable().optional(),
  answer: z.record(z.string(), z.unknown()).nullable().optional(),
  evidence: z.array(DecisionEvidenceSchema).optional().default([]),
  leak_check: DecisionLeakCheckSchema.nullable().optional(),
  details: z.record(z.string(), z.unknown()).optional().default({}),
});
export type Decision = z.infer<typeof DecisionSchema>;

export const DecisionsSchema = z.array(DecisionSchema);
