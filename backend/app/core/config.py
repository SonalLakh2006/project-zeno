from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


class Settings:
    def __init__(self) -> None:
        self.env: str = os.getenv("ZENO_ENV", "development")
        self.app_name: str = os.getenv("ZENO_APP_NAME", "ZENO")
        self.database_url: str = os.getenv(
            "ZENO_DATABASE_URL", f"sqlite:///{(BASE_DIR / 'zeno.db').as_posix()}"
        )
        jwt_secret = os.getenv("ZENO_JWT_SECRET", "")
        if not jwt_secret:
            # Persist a dev secret only in memory unless configured via env.
            secret_file = BASE_DIR / ".dev_jwt_secret"
            if self.env == "development":
                if secret_file.exists():
                    jwt_secret = secret_file.read_text(encoding="utf-8").strip()
                else:
                    jwt_secret = secrets.token_urlsafe(48)
                    secret_file.write_text(jwt_secret, encoding="utf-8")
            else:
                raise RuntimeError("ZENO_JWT_SECRET must be set in production.")
        self.jwt_secret: str = jwt_secret
        self.access_token_expire_minutes: int = int(
            os.getenv("ZENO_ACCESS_TOKEN_EXPIRE_MINUTES", "60")
        )
        self.refresh_token_expire_days: int = int(
            os.getenv("ZENO_REFRESH_TOKEN_EXPIRE_DAYS", "14")
        )
        storage_raw = os.getenv("ZENO_STORAGE_DIR", str(BASE_DIR / "storage"))
        self.storage_dir: Path = Path(storage_raw).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.max_upload_bytes: int = 15 * 1024 * 1024  # 15 MB

        origins_raw = os.getenv(
            "ZENO_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        )
        self.cors_origins: list[str] = [
            o.strip() for o in origins_raw.split(",") if o.strip()
        ]

        # AI Gateway settings (strictly env-driven; never hardcoded)
        self.llm_primary: str = os.getenv("ZENO_LLM_PRIMARY", "auto").lower()
        self.llm_fallback: str = os.getenv("ZENO_LLM_FALLBACK", "").lower()

        self.openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
        self.openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        gemini_fb_raw = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite,gemini-3.5-flash")
        self.gemini_fallback_models: list[str] = [
            m.strip() for m in gemini_fb_raw.split(",") if m.strip()
        ]

        self.anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
        self.anthropic_model: str = os.getenv(
            "ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"
        ).strip()

        self.local_llm_base_url: str = os.getenv("ZENO_LOCAL_LLM_BASE_URL", "").strip()
        self.local_llm_model: str = os.getenv("ZENO_LOCAL_LLM_MODEL", "").strip()

        self.rate_limit_auth_per_min: int = int(
            os.getenv("ZENO_RATE_LIMIT_AUTH_PER_MIN", "30")
        )
        self.rate_limit_ai_per_min: int = int(
            os.getenv("ZENO_RATE_LIMIT_AI_PER_MIN", "20")
        )
        self.allow_admin_self_register: bool = (
            os.getenv("ZENO_ALLOW_ADMIN_SELF_REGISTER", "false").lower() == "true"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
