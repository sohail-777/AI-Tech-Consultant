import { KnowledgeResponseSchema, type KnowledgeResponse } from "../types.js";

export type KnowledgeResult =
  | { ok: true; data: KnowledgeResponse; latencyMs: number }
  | { ok: false; error: "timeout" | "http_error" | "network" | "bad_contract"; detail: string };

export interface KnowledgeClientOptions {
  baseUrl: string; token?: string; timeoutMs?: number; retries?: number; fetchImpl?: typeof fetch;
}

/** Typed client for the Task 1 API only. Never imports Task 1 internals. */
export class KnowledgeClient {
  private o: Required<Omit<KnowledgeClientOptions, "token">> & { token?: string };
  constructor(o: KnowledgeClientOptions) {
    this.o = { timeoutMs: 20000, retries: 2, fetchImpl: fetch, ...o };
  }

  async query(question: string, requestId: string, context?: string): Promise<KnowledgeResult> {
    let last: KnowledgeResult = { ok: false, error: "network", detail: "not attempted" };
    for (let attempt = 0; attempt <= this.o.retries; attempt++) {
      const t0 = Date.now();
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), this.o.timeoutMs);
      try {
        const res = await this.o.fetchImpl(`${this.o.baseUrl.replace(/\/$/, "")}/query`, {
          method: "POST", signal: ctl.signal,
          headers: { "content-type": "application/json", "x-request-id": requestId, ...(this.o.token ? { authorization: `Bearer ${this.o.token}` } : {}) },
          body: JSON.stringify({ question: question.slice(0, 2000), context: context?.slice(0, 4000), request_id: requestId }),
        });
        if (!res.ok) {
          last = { ok: false, error: "http_error", detail: `HTTP ${res.status}` };
          if (res.status < 500 && res.status !== 429) return last; // permanent client error: do not retry
        } else {
          const parsed = KnowledgeResponseSchema.safeParse(await res.json());
          if (!parsed.success) return { ok: false, error: "bad_contract", detail: parsed.error.message.slice(0, 200) };
          return { ok: true, data: parsed.data, latencyMs: Date.now() - t0 };
        }
      } catch (e) {
        const aborted = e instanceof Error && e.name === "AbortError";
        last = { ok: false, error: aborted ? "timeout" : "network", detail: String(e).slice(0, 200) };
      } finally {
        clearTimeout(timer);
      }
      await new Promise((r) => setTimeout(r, Math.min(2 ** attempt * 200, 2000)));
    }
    return last;
  }
}
