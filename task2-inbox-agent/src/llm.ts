import Anthropic from "@anthropic-ai/sdk";

export interface LlmResult { text: string; model: string; inputTokens: number; outputTokens: number; latencyMs: number; costUsd: number }

// USD per million tokens (input, output). Verify against current pricing before reporting costs.
export const PRICES: Record<string, [number, number]> = {
  "claude-haiku-4-5": [1, 5], "claude-sonnet-4-5": [3, 15], "claude-opus-4-5": [5, 25],
};

export interface Llm { available: boolean; complete(system: string, user: string, model: string, maxTokens?: number): Promise<LlmResult> }

export class ClaudeLlm implements Llm {
  private client?: Anthropic;
  constructor(private apiKey = process.env.ANTHROPIC_API_KEY) { if (this.apiKey) this.client = new Anthropic({ apiKey: this.apiKey }); }
  get available() { return !!this.client; }
  async complete(system: string, user: string, model: string, maxTokens = 700): Promise<LlmResult> {
    if (!this.client) throw new Error("ANTHROPIC_API_KEY not set");
    const t0 = Date.now();
    const r = await this.client.messages.create({ model, max_tokens: maxTokens, system, messages: [{ role: "user", content: user }] });
    const text = r.content.map((b) => (b.type === "text" ? b.text : "")).join("");
    const [pi, po] = PRICES[model] ?? [0, 0];
    return { text, model, inputTokens: r.usage.input_tokens, outputTokens: r.usage.output_tokens, latencyMs: Date.now() - t0,
      costUsd: (r.usage.input_tokens * pi + r.usage.output_tokens * po) / 1e6 };
  }
}

export const offlineLlm: Llm = { available: false, async complete() { throw new Error("offline"); } };
