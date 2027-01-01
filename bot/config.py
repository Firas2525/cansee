from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# القيم الثابتة من API.md (لا تُغيّر إلا عند تحديث التوثيق)
RELAY_BASE_URL = "https://youchancy.vercel.app"
PARENT_ID = 2930767
CURRENCY_CODE = "NPS"
CURRENCY = "NPS"
MONEY_STATUS = 5
RELAY_TIMEOUT_SECONDS = 25  # مهلة الوسيط بـ iChancy 20 ثانية + هامش


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def parse_admin_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            continue
    return frozenset(ids)


@dataclass
class Settings:
    bot_token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", "").strip())
    relay_key: str = field(default_factory=lambda: os.getenv("RELAY_KEY", "").strip())
    agent_username: str = field(default_factory=lambda: os.getenv("AGENT_USERNAME", "").strip())
    agent_password: str = field(default_factory=lambda: os.getenv("AGENT_PASSWORD", "").strip())
    admin_ids: frozenset[int] = field(default_factory=lambda: parse_admin_ids(os.getenv("ADMIN_IDS", "")))

    mode: str = field(default_factory=lambda: os.getenv("MODE", "webhook" if os.getenv("RENDER_EXTERNAL_URL") else "polling").strip().lower())
    public_base_url: str = field(
        default_factory=lambda: (
            os.getenv("PUBLIC_BASE_URL")
            or os.getenv("RENDER_EXTERNAL_URL")
            or ""
        ).strip().rstrip("/")
    )
    webhook_path: str = field(default_factory=lambda: os.getenv("WEBHOOK_PATH", "/webhook").strip())
    webhook_secret: str = field(default_factory=lambda: os.getenv("WEBHOOK_SECRET", "").strip() or secrets.token_urlsafe(32))
    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0").strip())
    port: int = field(default_factory=lambda: int(os.getenv("WEBHOOK_PORT", os.getenv("PORT", "8000"))))

    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "./data")).expanduser())
    admins_only: bool = field(default_factory=lambda: env_flag("ADMINS_ONLY", False))
    maintenance: bool = field(default_factory=lambda: env_flag("MAINTENANCE", False))

    def __post_init__(self) -> None:
        if self.mode not in {"webhook", "polling"}:
            self.mode = "polling"
        if not self.webhook_path.startswith("/"):
            self.webhook_path = "/" + self.webhook_path
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bot.db"

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    def secrets_set(self) -> dict[str, bool]:
        """حالة ضبط الأسرار فقط، بدون إظهار أي قيمة."""
        return {
            "RELAY_KEY": bool(self.relay_key),
            "AGENT_USERNAME": bool(self.agent_username),
            "AGENT_PASSWORD": bool(self.agent_password),
        }


settings = Settings()
