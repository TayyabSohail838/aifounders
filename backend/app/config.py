"""Runtime settings, read once from the environment (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    """Minimal .env loader so we don't need python-dotenv. Real env vars win."""
    for candidate in (BACKEND_DIR / ".env", ROOT_DIR / ".env"):
        if not candidate.exists():
            continue
        for raw in candidate.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", ""))

    # Preference lists: the first model the provider actually serves is used.
    # Every entry is free on the provider's free tier (see docs/AI_DISCLOSURE.md).
    groq_models: list[str] = field(
        default_factory=lambda: _list(
            "GROQ_MODELS",
            "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b,llama-3.3-70b-versatile",
        )
    )
    gemini_models: list[str] = field(
        default_factory=lambda: _list(
            "GEMINI_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash"
        )
    )
    # Order in which providers are tried for each call.
    provider_order: list[str] = field(default_factory=lambda: _list("LLM_PROVIDERS", "groq,gemini"))
    transcribe_model: str = field(
        default_factory=lambda: os.getenv("TRANSCRIBE_MODEL", "whisper-large-v3-turbo")
    )

    # Serverless hosts (Vercel) stop a function once it has answered, so stages
    # run inside the request that asks for them (POST /api/runs/{id}/advance)
    # instead of in the background. Turned on automatically on Vercel.
    serverless: bool = field(
        default_factory=lambda: os.getenv("SERVERLESS", "1" if os.getenv("VERCEL") else "0").lower()
        in ("1", "true", "yes")
    )
    # When set, runs are stored in Supabase Postgres instead of SQLite.
    # Use the secret (service_role) key: it stays on the server.
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").strip())
    supabase_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SECRET_KEY", "").strip())

    db_path: Path = field(
        default_factory=lambda: Path(os.getenv(
            "DB_PATH",
            "/tmp/proofline.db" if os.getenv("VERCEL") else str(BACKEND_DIR / "data" / "proofline.db"),
        ))
    )
    frontend_dist: Path = field(
        default_factory=lambda: Path(os.getenv("FRONTEND_DIST", str(ROOT_DIR / "frontend" / "dist")))
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _list("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    )
    # Protects the shared free quota of a public deployment. Visitors who bring
    # their own key are not limited.
    runs_per_hour_per_ip: int = field(default_factory=lambda: int(os.getenv("RUNS_PER_HOUR", "6")))
    max_concurrency: int = field(default_factory=lambda: int(os.getenv("LLM_CONCURRENCY", "3")))
    llm_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT", "60")))
    # "fake" swaps every model call for a deterministic offline stub (tests, demos without keys).
    llm_mode: str = field(default_factory=lambda: os.getenv("LLM_MODE", "live"))


settings = Settings()
