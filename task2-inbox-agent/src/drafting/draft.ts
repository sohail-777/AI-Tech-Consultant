import { randomUUID } from "node:crypto";
import { classify, heuristicClassify } from "../email/classify.js";
import type { KnowledgeClient, KnowledgeResult } from "../knowledge-client/client.js";
import type { Llm } from "../llm.js";
import { DraftSchema, HIGH_RISK, type Category, type Draft, type Email, type KnowledgeStatus, type Source } from "../types.js";
import { guardReply, holdingReply } from "./guard.js";
import type { PromptRegistry } from "./prompts.js";

const NEEDS_KNOWLEDGE: ReadonlySet<Category> = new Set(["how_to", "troubleshooting"]);
const FEASIBILITY: ReadonlySet<Category> = new Set(["project_request", "quote_request"]);

export interface DrafterDeps { knowledge: KnowledgeClient; llm: Llm; prompts: PromptRegistry; draftModel: string; classifyModel: string }
export interface DraftMetrics { costUsd: number; latencyMs: number; classifierFallback: boolean }

/** Send Task 1 a focused question (not the whole email): sentences that ask something, else subject + first sentence. */
export function extractQuestion(email: Email): string {
  const sentences = email.body.replace(/\s+/g, " ").split(/(?<=[.?!])\s+/).filter((s) => s.length > 3);
  const asks = sentences.filter((s) => /\?$|^(how|where|what|can|is it possible|do you)\b/i.test(s));
  const picked = (asks.length ? asks : sentences.slice(0, 2)).join(" ").slice(0, 300);
  return `${email.subject}. ${picked}`.slice(0, 340);
}

function firstName(from: string): string {
  const m = from.match(/^\s*"?([A-Za-z][A-Za-z'-]+)/);
  return m?.[1] ?? "there";
}

export async function draftEmail(email: Email, d: DrafterDeps): Promise<{ draft: Draft; metrics: DraftMetrics }> {
  const t0 = Date.now();
  const requestId = randomUUID().slice(0, 12);
  const c = await classify(email, d.llm, d.classifyModel);
  const cls = c.result;
  const flags: string[] = [];
  if (cls.injectionSuspected) flags.push("possible_prompt_injection");
  if (c.fallback) flags.push("classifier_fallback");
  let cost = c.costUsd;

  // 1) Ask Task 1 (through its API only) when the email needs product facts.
  let ks: KnowledgeStatus = "not_needed";
  let sources: Source[] = [];
  let evidence = "";
  const wantsKnowledge = NEEDS_KNOWLEDGE.has(cls.category) || FEASIBILITY.has(cls.category) || cls.category === "refund_cancellation";
  if (wantsKnowledge) {
    const kr: KnowledgeResult = await d.knowledge.query(extractQuestion(email), requestId);
    if (!kr.ok) { ks = "unavailable"; flags.push(`knowledge_${kr.error}`); }
    else if (kr.data.status === "answered") {
      ks = "answered"; evidence = kr.data.answer;
      sources = [...new Map(kr.data.sources.map((s) => [s.url, { title: s.title, url: s.url, relevance: s.relevance }])).values()];
    } else { ks = "insufficient_evidence"; flags.push("knowledge_missing"); }
  }

  const name = firstName(email.from);
  const risky = HIGH_RISK.has(cls.category);
  let reply = "";
  let model = "template";
  const allowed = sources.map((s) => s.url);

  if (NEEDS_KNOWLEDGE.has(cls.category) && ks === "unavailable") {
    reply = ""; // never fabricate when the knowledge service is down
  } else if (NEEDS_KNOWLEDGE.has(cls.category) && ks === "insufficient_evidence") {
    reply = `Hi ${name},\n\nThanks for your message. I want to make sure I give you accurate information, so I'm checking this with our product team and will get back to you shortly.\n\nBest regards,\nSupport Team`;
  } else if (risky) {
    reply = holdingReply(name, cls.category);
    if (d.llm.available) {
      try {
        const r = await d.llm.complete(d.prompts.system(), `<email>\nFrom: ${email.from}\nSubject: ${email.subject}\n\n${email.body}\n</email>\n<category>${cls.category}</category>\n<evidence>${evidence || "none"}</evidence>\nWrite the reply.`, d.draftModel);
        cost += r.costUsd; model = r.model; reply = r.text.trim();
      } catch { flags.push("llm_error"); model = "template"; }
    }
  } else if (cls.category === "follow_up") {
    reply = `Hi ${name},\n\nThanks for following up. I'm checking on the status of your earlier request and will update you as soon as I have details.\n\nBest regards,\nSupport Team`;
  } else if (cls.category === "other") {
    reply = `Hi ${name},\n\nThanks for your message. A team member will review it and reply to you.\n\nBest regards,\nSupport Team`;
  } else if (ks === "answered") {
    if (d.llm.available) {
      try {
        const r = await d.llm.complete(d.prompts.system(), `<email>\nFrom: ${email.from}\nSubject: ${email.subject}\n\n${email.body}\n</email>\n<evidence>\n${evidence}\n${sources.map((s) => s.url).join("\n")}\n</evidence>\nWrite the reply.`, d.draftModel);
        cost += r.costUsd; model = r.model; reply = r.text.trim();
      } catch { flags.push("llm_error"); }
    }
    if (!reply) { reply = `Hi ${name},\n\nThanks for reaching out. ${evidence}\n\nSource: ${sources[0]?.url ?? ""}\n\nBest regards,\nSupport Team`; model = "template-from-evidence"; }
  }

  // 2) Policy guard on the generated text.
  if (reply) {
    const g = guardReply(reply, cls.category, allowed);
    if (g.violations.length) {
      flags.push(...g.violations);
      reply = risky || cls.category === "follow_up" ? holdingReply(name, cls.category === "follow_up" ? "other" : cls.category) : reply;
      if (!risky && g.violations.includes("unverified_link")) reply = reply.replace(/https?:\/\/\S+/g, "[link removed: unverified]");
    }
  }

  const needsHuman = risky || flags.length > 0 || ks !== "answered" || cls.urgency === "urgent" || cls.category === "other";
  const draft = DraftSchema.parse({
    emailId: email.id, category: cls.category, urgency: cls.urgency, summary: cls.summary, reply, sources,
    knowledgeStatus: ks, risk: risky ? "high" : NEEDS_KNOWLEDGE.has(cls.category) ? "medium" : "low",
    requiresHumanApproval: needsHuman,
    nextAction: ks === "unavailable" ? "Retry when the Knowledge Brain is back, or answer manually." : ks === "insufficient_evidence" ? "Escalated to expert via Knowledge Brain; follow up with customer." : cls.category === "follow_up" ? "Check status of the earlier request." : undefined,
    followUpDate: ks === "insufficient_evidence" || cls.category === "follow_up" ? new Date(Date.now() + 2 * 864e5).toISOString().slice(0, 10) : undefined,
    flags, promptVersion: `${d.prompts.active}/${"cls-v1"}`, model, requestId,
  });
  return { draft, metrics: { costUsd: cost, latencyMs: Date.now() - t0, classifierFallback: c.fallback } };
}
export { heuristicClassify };
