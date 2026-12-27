"""Explicit, local-first runtime configuration. No automatic provider fallback."""
from dataclasses import dataclass, field
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def enabled(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Settings:
    private_dir: Path
    database_url: str = field(default="", repr=False)
    provider: str = "offline"
    model: str = ""
    openai_key: str = field(default="", repr=False)
    share_profile: bool = False
    share_chat_history: bool = False
    trace_enabled: bool = False
    langsmith_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(ROOT / ".env", override=False)
        return cls(
            private_dir=Path(os.getenv("PRIVATE_DATA_DIR") or ROOT / ".private"),
            database_url=os.getenv("DATABASE_URL", "").strip(),
            provider=os.getenv("AI_PROVIDER", "offline").strip().lower(),
            model=os.getenv("OPENAI_MODEL", "").strip(),
            openai_key=os.getenv("OPENAI_API_KEY", ""),
            share_profile=enabled("AI_SHARE_PROFILE"),
            share_chat_history=enabled("AI_SHARE_CHAT_HISTORY"),
            trace_enabled=enabled("LANGSMITH_TRACING"),
            langsmith_key=os.getenv("LANGSMITH_API_KEY", ""),
        )

    def __post_init__(self):
        if self.provider not in {"offline", "openai"}:
            raise ValueError("AI_PROVIDER must be offline or openai.")
