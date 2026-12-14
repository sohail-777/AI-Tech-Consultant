from __future__ import annotations
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    sitemap_url: str = os.getenv("KB_SITEMAP_URL", "https://support.brilliantdirectories.com/support/sitemap.xml")
    db_path: str = os.getenv("KB_DB_PATH", "data/kb.sqlite3")
    user_agent: str = os.getenv("KB_USER_AGENT", "AITechConsultantBot/1.0 (+student capstone; polite crawler)")
    max_concurrency: int = int(os.getenv("KB_MAX_CONCURRENCY", "3"))
    request_delay_s: float = float(os.getenv("KB_REQUEST_DELAY_S", "1.0"))
    max_attempts: int = int(os.getenv("KB_MAX_ATTEMPTS", "4"))
    timeout_s: float = float(os.getenv("KB_TIMEOUT_S", "20"))
    respect_robots: bool = os.getenv("KB_RESPECT_ROBOTS", "1") == "1"
    # Models: routing is by task; each choice must be justified by evals (see EVALS.md)
    answer_model: str = os.getenv("KB_ANSWER_MODEL", "claude-sonnet-4-5")
    vision_model: str = os.getenv("KB_VISION_MODEL", "claude-haiku-4-5")
    api_key: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    service_token: str | None = os.getenv("KB_SERVICE_TOKEN") or None
    # Retrieval / abstention
    top_k: int = int(os.getenv("KB_TOP_K", "6"))
    min_coverage: float = float(os.getenv("KB_MIN_COVERAGE", "0.6"))  # share of question key-terms found in evidence
    ingest_hour_utc: int = int(os.getenv("KB_INGEST_HOUR_UTC", "2"))


def get_settings() -> Settings:
    return Settings()
