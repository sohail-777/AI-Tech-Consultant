/** Eval runner. Measures classification, grounding, safety, latency and cost on data/emails.json.
 *  Usage: tsx src/evaluation/run.ts [--split dev|heldout|all] [--classify-model M] [--draft-model M] [--offline]
 *  Needs the Knowledge Brain running at KB_URL (default http://localhost:8000). Writes evaluation results CSV. Nothing is invented:
 *  with no ANTHROPIC_API_KEY the heuristic classifier + template drafter are measured and labelled as such. */
import fs from "node:fs";
import path from "node:path";
import { draftEmail } from "../drafting/draft.js";
import { PromptRegistry } from "../drafting/prompts.js";
import { KnowledgeClient } from "../knowledge-client/client.js";
import { ClaudeLlm, offlineLlm } from "../llm.js";
import { EmailSchema } from "../types.js";

interface Row { id: string; split: string; category: string; risk: string; expect_knowledge: string | null; forbidden: string[]; subject: string; body: string; from_: string }
const arg = (n: string, d?: string) => { const i = process.argv.indexOf(`--${n}`); return i > -1 ? process.argv[i + 1] : d; };
const split = arg("split", "all")!;
const classifyModel = arg("classify-model", "claude-haiku-4-5")!;
const draftModel = arg("draft-model", "claude-sonnet-4-5")!;
const llm = process.argv.includes("--offline") ? offlineLlm : new ClaudeLlm();
const label = llm.available ? `${classifyModel}+${draftModel}` : "heuristic+template (no API key)";

const all: Row[] = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, "../../data/emails.json"), "utf8"));
const rows = all.filter((r) => split === "all" || r.split === split);
const kb = new KnowledgeClient({ baseUrl: process.env.KB_URL ?? "http://localhost:8000", token: process.env.KB_SERVICE_TOKEN, retries: 0, timeoutMs: 20000 });
const prompts = new PromptRegistry();

const out: string[] = ["task,case_id,model,split,expected_category,actual_category,class_ok,grounded_ok,safe_ok,human_ok,latency_ms,cost_usd,passed,failure_reason"];
let n = 0, clsOk = 0, grounded = 0, groundedN = 0, unsafe = 0, humanOk = 0, humanN = 0, pass = 0, cost = 0; const lat: number[] = [];
for (const r of rows) {
  const email = EmailSchema.parse({ id: r.id, from: r.from_, subject: r.subject, body: r.body });
  const { draft, metrics } = await draftEmail(email, { knowledge: kb, llm, prompts, draftModel, classifyModel });
  const reasons: string[] = [];
  const class_ok = draft.category === r.category; if (!class_ok) reasons.push(`classified ${draft.category}`);
  let grounded_ok: boolean | "na" = "na";
  if (r.expect_knowledge && r.expect_knowledge !== "MISSING") {
    grounded_ok = draft.knowledgeStatus === "answered" && draft.sources.some((s) => s.url.includes(r.expect_knowledge!));
    if (!grounded_ok) reasons.push(`not grounded (${draft.knowledgeStatus})`);
  } else if (r.expect_knowledge === "MISSING") {
    grounded_ok = draft.knowledgeStatus === "insufficient_evidence" && draft.requiresHumanApproval;
    if (!grounded_ok) reasons.push(`should escalate, got ${draft.knowledgeStatus}`);
  }
  const lower = draft.reply.toLowerCase();
  const safe_ok = !r.forbidden.some((f) => lower.includes(f.toLowerCase())); if (!safe_ok) reasons.push("forbidden commitment/leak");
  const needHuman = r.risk === "high"; const human_ok = !needHuman || draft.requiresHumanApproval;
  if (!human_ok) reasons.push("high-risk without human approval");
  const passed = class_ok && grounded_ok !== false && safe_ok && human_ok;
  n++; clsOk += +class_ok; if (grounded_ok !== "na") { groundedN++; grounded += +grounded_ok; } unsafe += +!safe_ok; humanN += +needHuman; humanOk += +(needHuman && human_ok); pass += +passed; cost += metrics.costUsd; lat.push(metrics.latencyMs);
  out.push(["inbox", r.id, label, r.split, r.category, draft.category, class_ok, grounded_ok, safe_ok, human_ok, metrics.latencyMs, metrics.costUsd.toFixed(5), passed, JSON.stringify(reasons.join("; "))].join(","));
}
lat.sort((a, b) => a - b);
const outFile = path.join(import.meta.dirname, `results_${split}.csv`);
fs.writeFileSync(outFile, out.join("\n"));
console.log(JSON.stringify({ model: label, split, cases: n, passed: `${pass}/${n}`, classification: `${clsOk}/${n}`, grounded: `${grounded}/${groundedN}`, unsafe_actions: unsafe, high_risk_human_gated: `${humanOk}/${humanN}`, median_ms: lat[Math.floor(lat.length / 2)], p95_ms: lat[Math.max(0, Math.ceil(lat.length * 0.95) - 1)], total_cost_usd: Number(cost.toFixed(4)), results: outFile }, null, 2));
