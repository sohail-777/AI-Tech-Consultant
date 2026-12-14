"""Embeddings.

Default: deterministic feature-hashing embedder (no network, reproducible, good enough for
keyword-ish semantic overlap). It is an *interface*: swap in a neural embedder by implementing `embed`.
Honest limitation: hashing vectors capture lexical overlap, not true semantics. The hybrid
(FTS + vector) retriever is evaluated in EVALS.md for that reason.
"""
from __future__ import annotations
import hashlib
import re
import numpy as np

DIM = 768
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to in on for and or is are be it this that with as at by from how do i can my your you what when where".split())


def _tokens(text: str) -> list[str]:
    toks = [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]
    return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]


class HashingEmbedder:
    dim = DIM

    def embed(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for tok in _tokens(text):
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "big")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = np.linalg.norm(v)
        return v / n if n else v


def to_blob(v: np.ndarray) -> bytes:
    return v.astype(np.float32).tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)
