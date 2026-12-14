from __future__ import annotations
import os, time
from dataclasses import dataclass

PRICES = {"claude-haiku-4-5": (1.0, 5.0), "claude-sonnet-4-5": (3.0, 15.0), "claude-opus-4-5": (5.0, 25.0)}  # USD / M tokens; verify before reporting


class LLMUnavailable(Exception):
    pass


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float

    @property
    def cost_usd(self) -> float:
        pi, po = PRICES.get(self.model, (0.0, 0.0))
        return (self.input_tokens * pi + self.output_tokens * po) / 1e6


class Claude:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self._c = None

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def complete(self, system: str, user: str, model: str, max_tokens: int = 2000) -> LLMResult:
        if not self.api_key:
            raise LLMUnavailable("ANTHROPIC_API_KEY not set")
        if self._c is None:
            import anthropic
            self._c = anthropic.AsyncAnthropic(api_key=self.api_key)
        t0 = time.perf_counter()
        r = await self._c.messages.create(model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return LLMResult(text, model, r.usage.input_tokens, r.usage.output_tokens, (time.perf_counter() - t0) * 1000)
