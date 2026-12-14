import express from "express";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { z } from "zod";
import { draftEmail, type DrafterDeps } from "./drafting/draft.js";
import { PromptRegistry } from "./drafting/prompts.js";
import { FeedbackStore, REASON_TAGS, TAG_TO_RULE, sameText } from "./feedback/store.js";
import { KnowledgeClient } from "./knowledge-client/client.js";
import { ClaudeLlm } from "./llm.js";
import { CategorySchema, EmailSchema, type Draft, type Email } from "./types.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const DATA = process.env.INBOX_DATA_DIR ?? path.join(here, "..", "data");

export function createServer(deps?: Partial<DrafterDeps> & { store?: FeedbackStore }) {
  const prompts = deps?.prompts ?? new PromptRegistry(path.join(DATA, "prompts.json"));
  const store = deps?.store ?? new FeedbackStore(path.join(DATA, "state.json"));
  const knowledge = deps?.knowledge ?? new KnowledgeClient({ baseUrl: process.env.KB_URL ?? "http://localhost:8000", token: process.env.KB_SERVICE_TOKEN });
  const d: DrafterDeps = { knowledge, llm: deps?.llm ?? new ClaudeLlm(), prompts, draftModel: deps?.draftModel ?? process.env.DRAFT_MODEL ?? "claude-sonnet-4-5", classifyModel: deps?.classifyModel ?? process.env.CLASSIFY_MODEL ?? "claude-haiku-4-5" };
  const emails = new Map<string, Email>();
  const drafts = new Map<string, Draft>();
  const outbox: { emailId: string; text: string; by: string; simulated: true }[] = [];

  const app = express();
  app.use(express.json({ limit: "200kb" }));

  app.get("/", (_req, res) => res.sendFile(path.join(here, "ui", "index.html")));
  app.get("/samples.json", (_req, res) => res.sendFile(path.join(here, "ui", "samples.json")));
  app.get("/api/health", (_q, res) => res.json({ status: "ok", llm: d.llm.available ? "claude" : "offline-fallback", promptVersion: prompts.active }));

  app.post("/api/emails", async (req, res) => {
    const p = EmailSchema.safeParse(req.body);
    if (!p.success) return res.status(422).json({ error: "invalid_email", detail: p.error.issues });
    emails.set(p.data.id, p.data);
    const { draft, metrics } = await draftEmail(p.data, d);
    drafts.set(p.data.id, draft);
    // Autonomous path (off by default): only if every guard holds.
    const gate = store.canAutoSend(draft);
    if (gate.ok && !draft.requiresHumanApproval) {
      const s = store.send(p.data.id, draft.reply, "agent");
      if (s.sent) {
        outbox.push({ emailId: p.data.id, text: draft.reply, by: "agent", simulated: true });
        store.record({ emailId: p.data.id, originalEmail: p.data.body, predictedCategory: draft.category, sources: draft.sources.map((x) => x.url), draft: draft.reply, finalReply: draft.reply, outcome: "auto_sent", reasonTags: [], promptVersion: draft.promptVersion, model: draft.model, flags: draft.flags });
        store.autonomy(draft.category).sinceAudit++;
        return res.status(201).json({ draft, metrics, autoSent: true, auditQueued: gate.audit });
      }
    }
    res.status(201).json({ draft, metrics, autoSent: false });
  });

  app.get("/api/emails", (_q, res) => res.json([...emails.values()].map((e) => ({ email: e, draft: drafts.get(e.id) ?? null, sent: store.state.sent[e.id] ?? null }))));

  const ReviewSchema = z.object({
    action: z.enum(["approve", "edit", "reject", "escalate"]),
    finalReply: z.string().max(20000).optional(), reviewer: z.string().default("reviewer"),
    reasonTags: z.array(z.enum(REASON_TAGS)).default([]), reasonText: z.string().max(1000).optional(), audit: z.boolean().default(false),
  });
  app.post("/api/emails/:id/review", (req, res) => {
    const id = req.params.id as string;
    const email = emails.get(id), draft = drafts.get(id);
    if (!email || !draft) return res.status(404).json({ error: "not_found" });
    const b = ReviewSchema.safeParse(req.body);
    if (!b.success) return res.status(422).json({ error: "invalid_review", detail: b.error.issues });
    const r = b.data;
    if ((r.action === "edit" || r.action === "reject") && !r.finalReply?.trim() && r.action === "edit") return res.status(422).json({ error: "edit requires finalReply" });
    if (draft.knowledgeStatus === "unavailable" && r.action === "approve") return res.status(409).json({ error: "cannot_approve_empty_draft" });
    const finalText = r.action === "approve" ? (r.finalReply ?? draft.reply) : r.finalReply ?? null;
    let outcome: "approved_unchanged" | "edited" | "rejected" | "escalated";
    if (r.action === "approve" || r.action === "edit") outcome = finalText !== null && sameText(finalText, draft.reply) ? "approved_unchanged" : "edited"; // clicking approve is NOT enough: text must match
    else outcome = r.action === "reject" ? "rejected" : "escalated";
    let send = { sent: false, duplicate: false };
    if (finalText && outcome !== "escalated" && !(r.action === "reject" && !finalText)) {
      send = store.send(id, finalText, r.reviewer);
      if (send.sent) outbox.push({ emailId: id, text: finalText, by: r.reviewer, simulated: true });
    }
    if (send.duplicate) return res.status(409).json({ error: "already_sent" });
    const rec = store.record({ emailId: id, originalEmail: email.body, predictedCategory: draft.category, sources: draft.sources.map((x) => x.url), draft: draft.reply, finalReply: finalText, outcome, reasonTags: r.reasonTags, reasonText: r.reasonText, promptVersion: draft.promptVersion, model: draft.model, flags: draft.flags, audit: r.audit });
    res.json({ outcome, similarity: rec.similarity, sent: send.sent, autonomy: store.autonomy(draft.category) });
  });

  app.get("/api/autonomy", (_q, res) => res.json({ global: store.state.globalAutonomy, categories: store.state.autonomy, stats: store.stats() }));
  app.post("/api/autonomy/global", (req, res) => { store.setGlobal(!!req.body?.on); res.json({ global: store.state.globalAutonomy }); });
  app.post("/api/autonomy/:cat/enable", (req, res) => { const c = CategorySchema.safeParse(req.params.cat); if (!c.success) return res.status(404).end(); res.json(store.enable(c.data)); });
  app.post("/api/autonomy/:cat/disable", (req, res) => { const c = CategorySchema.safeParse(req.params.cat); if (!c.success) return res.status(404).end(); store.disable(c.data, "manual kill switch"); res.json({ ok: true }); });

  app.get("/api/learning", (_q, res) => res.json({ active: prompts.active, versions: prompts.versions, candidates: store.recurringTags().map((t) => ({ ...t, rule: TAG_TO_RULE[t.tag] })) }));
  app.post("/api/learning/propose", (req, res) => {
    const tag = z.enum(REASON_TAGS).safeParse(req.body?.tag); if (!tag.success) return res.status(422).end();
    const rule = TAG_TO_RULE[tag.data]; if (!rule) return res.status(422).json({ error: "no automatic rule for this tag; needs manual review" });
    res.status(201).json(prompts.propose(rule, `from recurring reviewer tag: ${tag.data}`));
  });
  app.post("/api/learning/rollback", (req, res) => { prompts.rollback(String(req.body?.version)); res.json({ active: prompts.active }); });

  app.get("/api/outbox", (_q, res) => res.json(outbox));
  return { app, store, prompts, d };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const { app } = createServer();
  const port = Number(process.env.PORT ?? 3000);
  const server = app.listen(port, () => console.log(`Inbox Agent on http://localhost:${port}`));
  server.on("error", (error: NodeJS.ErrnoException) => {
    if (error.code === "EADDRINUSE") {
      console.error(`Port ${port} is already in use. Stop the existing process or set PORT to another port.`);
      process.exitCode = 1;
      return;
    }

    console.error("Inbox Agent failed to start:", error);
    process.exitCode = 1;
  });
}
