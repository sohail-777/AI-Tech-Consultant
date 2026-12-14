"""Transcript parsing + staged (chunked) processing helpers."""
from __future__ import annotations
import re
from dataclasses import dataclass, field

TURN = re.compile(r"^\[(\d{1,2}:\d{2}:\d{2})\]\s*([^:(]+?)\s*(?:\(([^)]+)\))?\s*:\s*(.+)$")


@dataclass
class Turn:
    ts: str
    speaker: str
    role: str  # client | consultant | other
    text: str


@dataclass
class Transcript:
    meeting_id: str
    meta: dict[str, str] = field(default_factory=dict)
    turns: list[Turn] = field(default_factory=list)
    raw: str = ""


def parse_transcript(text: str, meeting_id: str | None = None) -> Transcript:
    meta: dict[str, str] = {}
    turns: list[Turn] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            if ":" in line:
                k, v = line[1:].split(":", 1)
                meta[k.strip().lower()] = v.strip()
            continue
        m = TURN.match(line)
        if m:
            ts, speaker, role, body = m.groups()
            r = (role or "").lower()
            role_n = "client" if "client" in r else "consultant" if "consult" in r or "agent" in r else "other"
            turns.append(Turn(ts, speaker.strip(), role_n, body.strip()))
        elif line and turns:  # continuation line
            turns[-1].text += " " + line
    return Transcript(meeting_id or meta.get("meeting_id", "M1"), meta, turns, text)


def chunk_turns(turns: list[Turn], size: int = 40, overlap: int = 4) -> list[list[Turn]]:
    """Overlapping windows so a requirement split across a boundary is still seen whole."""
    if len(turns) <= size:
        return [turns]
    out, i = [], 0
    while i < len(turns):
        out.append(turns[i:i + size])
        if i + size >= len(turns):
            break
        i += size - overlap
    return out
