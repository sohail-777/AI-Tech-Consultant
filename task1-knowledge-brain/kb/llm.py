"""Thin Claude wrapper. Offline mode (no API key) raises LLMUnavailable; callers degrade gracefully."""
from __future__ import annotations
import base64
import time
from dataclasses import dataclass
from .config import Settings

# USD per million tokens (input, output). Used for cost-per-task reporting. Verify against current pricing before reporting.
PRICES = {"claude-haiku-4-5": (1.0, 5.0), "claude-sonnet-4-5": (3.0, 15.0), "claude-opus-4-5": (5.0, 25.0)}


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
    def __init__(self, settings: Settings):
        self.s = settings
        self._client = None

    @property
    def available(self) -> bool:
        return bool(self.s.api_key)

    def _c(self):
        if not self.s.api_key:
            raise LLMUnavailable("ANTHROPIC_API_KEY not set")
        if self._client is None:
            import anthropic
            self._client = anthropic.AsyncAnthropic(api_key=self.s.api_key)
        return self._client

    async def complete(self, system: str, user: str, model: str, max_tokens: int = 700) -> LLMResult:
        t0 = time.perf_counter()
        r = await self._c().messages.create(model=model, max_tokens=max_tokens, system=system,
                                            messages=[{"role": "user", "content": user}])
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return LLMResult(text, model, r.usage.input_tokens, r.usage.output_tokens, (time.perf_counter() - t0) * 1000)

    async def describe_image(self, image: bytes, media_type: str, context: str) -> LLMResult:
        t0 = time.perf_counter()
        prompt = ("Describe this help-center screenshot for search indexing. List visible UI labels, buttons, settings and steps "
                  "EXACTLY as written. If text is unreadable, say 'unclear' rather than guessing. Max 120 words.\n"
                  f"Nearby article text: {context[:300]}")
        r = await self._c().messages.create(model=self.s.vision_model, max_tokens=300, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(image).decode()}},
            {"type": "text", "text": prompt}]}])
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return LLMResult(text, self.s.vision_model, r.usage.input_tokens, r.usage.output_tokens, (time.perf_counter() - t0) * 1000)
