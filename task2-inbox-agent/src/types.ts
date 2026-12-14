import { z } from "zod";

export const CATEGORIES = [
  "how_to", "troubleshooting", "project_request", "refund_cancellation",
  "complaint", "quote_request", "follow_up", "account_security", "other",
] as const;
export const CategorySchema = z.enum(CATEGORIES);
export type Category = z.infer<typeof CategorySchema>;

/** Categories that can never be sent autonomously (financial / commercial / reputation / security risk). */
export const HIGH_RISK: ReadonlySet<Category> = new Set<Category>([
  "refund_cancellation", "complaint", "quote_request", "project_request", "account_security",
]);

export const RiskSchema = z.enum(["low", "medium", "high"]);
export type Risk = z.infer<typeof RiskSchema>;

export const EmailSchema = z.object({
  id: z.string().min(1),
  from: z.string().min(3),
  subject: z.string(),
  body: z.string().min(1).max(20000),
  receivedAt: z.string().optional(),
  threadContext: z.string().max(4000).optional(),
});
export type Email = z.infer<typeof EmailSchema>;

export const ClassificationSchema = z.object({
  category: CategorySchema,
  urgency: z.enum(["low", "normal", "urgent"]),
  summary: z.string().min(1).max(500),
  injectionSuspected: z.boolean().default(false),
});
export type Classification = z.infer<typeof ClassificationSchema>;

export const SourceSchema = z.object({ title: z.string(), url: z.string(), relevance: z.number().min(0).max(1).optional() });
export type Source = z.infer<typeof SourceSchema>;

export const KnowledgeStatusSchema = z.enum(["answered", "insufficient_evidence", "unavailable", "not_needed"]);
export type KnowledgeStatus = z.infer<typeof KnowledgeStatusSchema>;

export const DraftSchema = z.object({
  emailId: z.string(),
  category: CategorySchema,
  urgency: z.enum(["low", "normal", "urgent"]),
  summary: z.string(),
  reply: z.string(),
  sources: z.array(SourceSchema),
  knowledgeStatus: KnowledgeStatusSchema,
  risk: RiskSchema,
  requiresHumanApproval: z.boolean(),
  nextAction: z.string().optional(),
  followUpDate: z.string().optional(),
  flags: z.array(z.string()),
  promptVersion: z.string(),
  model: z.string(),
  requestId: z.string(),
});
export type Draft = z.infer<typeof DraftSchema>;

/** Contract with Task 1 (see task1 /query). */
export const KnowledgeResponseSchema = z.object({
  answer: z.string(),
  status: z.enum(["answered", "insufficient_evidence"]),
  sources: z.array(z.object({
    title: z.string(), url: z.string(), relevance: z.number().optional(),
    section: z.string().nullish(), image_urls: z.array(z.string()).optional(), kind: z.string().optional(),
  })),
  confidence: z.number(),
  needs_human: z.boolean(),
  escalation_id: z.number().nullish(),
  request_id: z.string().nullish(),
  model: z.string().nullish(),
});
export type KnowledgeResponse = z.infer<typeof KnowledgeResponseSchema>;
