import fs from "node:fs";
import path from "node:path";
import { HIGH_RISK, type Category, type Draft } from "../types.js";

export type Outcome = "approved_unchanged" | "edited" | "rejected" | "escalated" | "auto_sent";
export const REASON_TAGS = ["too_long", "too_formal", "too_casual", "missing_greeting", "missing_link", "wrong_facts", "wrong_tone", "other"] as const;
export type ReasonTag = (typeof REASON_TAGS)[number];

export interface Interaction {
  id: string; emailId: string; originalEmail: string; predictedCategory: Category; sources: string[]; draft: string;
  finalReply: string | null; outcome: Outcome; reasonTags: ReasonTag[]; reasonText?: string; similarity: number;
  promptVersion: string; model: string; flags: string[]; ts: string; audit?: boolean;
}

export interface CategoryAutonomy {
  consecutiveUnchanged: number; eligible: boolean; enabled: boolean; autoSent: number; sinceAudit: number;
  recent: Outcome[]; revokedReason?: string; neverAutonomous: boolean;
}

export const AUTONOMY_THRESHOLD = 20;
export const AUDIT_EVERY = 5;       // every 5th autonomous send is also queued for human audit
export const WINDOW = 10;            // rolling quality window
export const MAX_BAD_IN_WINDOW = 2;  // >=2 edits/rejections in the last 10 => autonomy revoked

/** Documented comparison rule: strip, normalise line endings and collapse all whitespace runs. Case and punctuation DO count. */
export function normalise(s: string): string { return s.replace(/\r\n/g, "\n").replace(/\s+/g, " ").trim(); }
export function sameText(a: string, b: string): boolean { return normalise(a) === normalise(b); }
export function similarity(a: string, b: string): number {
  const ta = new Set(normalise(a).toLowerCase().split(" ")), tb = new Set(normalise(b).toLowerCase().split(" "));
  if (!ta.size && !tb.size) return 1;
  let inter = 0; for (const t of ta) if (tb.has(t)) inter++;
  return Math.round(((2 * inter) / (ta.size + tb.size)) * 1000) / 1000;
}

interface State { interactions: Interaction[]; autonomy: Record<string, CategoryAutonomy>; globalAutonomy: boolean; sent: Record<string, { text: string; ts: string; by: string }> }

export class FeedbackStore {
  state: State = { interactions: [], autonomy: {}, globalAutonomy: false, sent: {} };
  constructor(private file?: string) {
    if (file && fs.existsSync(file)) this.state = JSON.parse(fs.readFileSync(file, "utf8"));
  }
  private save() { if (this.file) { fs.mkdirSync(path.dirname(this.file), { recursive: true }); fs.writeFileSync(this.file, JSON.stringify(this.state, null, 2)); } }

  autonomy(cat: Category): CategoryAutonomy {
    return (this.state.autonomy[cat] ??= { consecutiveUnchanged: 0, eligible: false, enabled: false, autoSent: 0, sinceAudit: 0, recent: [], neverAutonomous: HIGH_RISK.has(cat) });
  }

  /** Idempotent send: a second send for the same email id is rejected (no duplicate sends after retries). */
  send(emailId: string, text: string, by: string): { sent: boolean; duplicate: boolean } {
    if (this.state.sent[emailId]) return { sent: false, duplicate: true };
    this.state.sent[emailId] = { text, ts: new Date().toISOString(), by }; this.save();
    return { sent: true, duplicate: false };
  }

  record(i: Omit<Interaction, "id" | "ts" | "similarity"> & { similarity?: number }): Interaction {
    const full: Interaction = { ...i, id: `int-${this.state.interactions.length + 1}`, ts: new Date().toISOString(), similarity: i.similarity ?? (i.finalReply ? similarity(i.draft, i.finalReply) : 0) };
    this.state.interactions.push(full);
    this.updateAutonomy(full);
    this.save();
    return full;
  }

  private updateAutonomy(i: Interaction) {
    const a = this.autonomy(i.predictedCategory);
    a.recent = [...a.recent, i.outcome].slice(-WINDOW);
    const clean = i.outcome === "approved_unchanged" && i.flags.length === 0 && !a.neverAutonomous;
    if (i.outcome === "auto_sent") {
      a.autoSent++; a.sinceAudit++; return;
    }
    if (i.audit && i.outcome !== "approved_unchanged") this.revoke(a, "failed human audit of an autonomous send");
    if (clean) { a.consecutiveUnchanged++; }
    else if (!a.neverAutonomous || i.outcome !== "approved_unchanged") { a.consecutiveUnchanged = 0; }
    if (!a.neverAutonomous && a.consecutiveUnchanged >= AUTONOMY_THRESHOLD) a.eligible = true;
    const bad = a.recent.filter((o) => o === "edited" || o === "rejected").length;
    if (a.enabled && bad >= MAX_BAD_IN_WINDOW) this.revoke(a, `quality dropped: ${bad} edits/rejections in last ${WINDOW}`);
    if (a.eligible && !clean && i.outcome !== "approved_unchanged") a.eligible = false; // the streak is broken
  }

  private revoke(a: CategoryAutonomy, reason: string) { a.enabled = false; a.eligible = false; a.consecutiveUnchanged = 0; a.revokedReason = reason; }

  /** Admin action: an eligible category still needs an explicit opt-in AND the global switch. */
  enable(cat: Category): { ok: boolean; reason: string } {
    const a = this.autonomy(cat);
    if (a.neverAutonomous) return { ok: false, reason: "high-risk category: always human reviewed" };
    if (!a.eligible) return { ok: false, reason: `needs ${AUTONOMY_THRESHOLD} consecutive unchanged drafts (has ${a.consecutiveUnchanged})` };
    a.enabled = true; a.revokedReason = undefined; this.save(); return { ok: true, reason: "enabled" };
  }
  disable(cat: Category, reason = "manual") { const a = this.autonomy(cat); this.revoke(a, reason); this.save(); }
  setGlobal(on: boolean) { this.state.globalAutonomy = on; this.save(); }

  /** Safe to auto-send only if every guard holds. */
  canAutoSend(d: Draft): { ok: boolean; why: string; audit: boolean } {
    const a = this.autonomy(d.category);
    if (!this.state.globalAutonomy) return { ok: false, why: "global autonomy off", audit: false };
    if (a.neverAutonomous || !a.enabled) return { ok: false, why: "category not enabled", audit: false };
    if (d.flags.length || d.knowledgeStatus !== "answered" || d.sources.length === 0 || d.urgency === "urgent") return { ok: false, why: "draft has flags / no grounding / urgent", audit: false };
    return { ok: true, why: "eligible", audit: (a.sinceAudit + 1) % AUDIT_EVERY === 0 };
  }

  stats() {
    const xs = this.state.interactions; const n = xs.length || 1;
    const c = (o: Outcome) => xs.filter((x) => x.outcome === o).length;
    return { interactions: xs.length, approvedUnchangedRate: c("approved_unchanged") / n, editRate: c("edited") / n, rejectRate: c("rejected") / n, autoSent: c("auto_sent") };
  }

  /** Recurring corrections -> candidate rules for the versioned prompt (never auto-activated). */
  recurringTags(category?: Category, min = 3): { tag: ReasonTag; count: number }[] {
    const counts = new Map<ReasonTag, number>();
    for (const x of this.state.interactions) if ((!category || x.predictedCategory === category) && (x.outcome === "edited" || x.outcome === "rejected")) for (const t of x.reasonTags) counts.set(t, (counts.get(t) ?? 0) + 1);
    return [...counts].filter(([, n]) => n >= min).map(([tag, count]) => ({ tag, count })).sort((a, b) => b.count - a.count);
  }
}

export const TAG_TO_RULE: Record<ReasonTag, string | null> = {
  too_long: "Keep replies under 120 words; lead with the answer.",
  too_formal: "Use a warm, conversational tone; avoid stiff phrases.",
  too_casual: "Use a professional tone; avoid slang and exclamation marks.",
  missing_greeting: "Always open with 'Hi <first name>,'.",
  missing_link: "When evidence includes an article URL, include it as 'More details: <url>'.",
  wrong_facts: null, wrong_tone: "Match the customer's level of formality.", other: null,
};
