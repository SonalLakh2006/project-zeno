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
        self.rate_limit_reset_per_min: int = int(
            os.getenv("ZENO_RATE_LIMIT_RESET_PER_MIN", "10")
        )
        self.allow_admin_self_register: bool = (
            os.getenv("ZENO_ALLOW_ADMIN_SELF_REGISTER", "false").lower() == "true"
        )

        # Cookie & CSRF settings (HttpOnly cookies + double-submit CSRF token)
        self.cookie_access_name: str = "zeno_access_token"
        self.cookie_refresh_name: str = "zeno_refresh_token"
        self.cookie_csrf_name: str = "zeno_csrf_token"
        self.csrf_header_name: str = "X-CSRF-Token"
        raw_secure = os.getenv("ZENO_COOKIE_SECURE", "").strip().lower()
        if raw_secure in {"true", "1", "yes"}:
            self.cookie_secure: bool = True
        elif raw_secure in {"false", "0", "no"}:
            self.cookie_secure = False
        else:
            self.cookie_secure = self.env == "production"
        samesite = os.getenv("ZENO_COOKIE_SAMESITE", "lax").strip().lower()
        self.cookie_samesite: str = samesite if samesite in {"lax", "strict", "none"} else "lax"
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise RuntimeError(
                "Invalid cookie configuration: ZENO_COOKIE_SAMESITE=none requires ZENO_COOKIE_SECURE=true."
            )
        if self.env == "production" and len(self.jwt_secret) < 32:
            raise RuntimeError("ZENO_JWT_SECRET must be at least 32 characters in production.")
        self.cookie_domain: str = os.getenv("ZENO_COOKIE_DOMAIN", "").strip()

        # Distributed rate limiting (Redis optional with explicit fallback reporting)
        self.redis_url: str = os.getenv("ZENO_REDIS_URL", os.getenv("REDIS_URL", "")).strip()
        backend_mode = os.getenv("ZENO_RATE_LIMIT_BACKEND", "auto").strip().lower()
        self.rate_limit_backend: str = backend_mode if backend_mode in {"auto", "redis", "memory"} else "auto"
        self.rate_limit_strict_redis: bool = (
            os.getenv("ZENO_RATE_LIMIT_STRICT_REDIS", "false").lower() == "true"
        )

        # Password reset & SMTP email delivery (strictly env-driven; never hardcoded)
        self.password_reset_expire_minutes: int = int(
            os.getenv("ZENO_PASSWORD_RESET_EXPIRE_MINUTES", "30")
        )
        self.frontend_base_url: str = os.getenv(
            "ZENO_FRONTEND_URL", "http://localhost:5173"
        ).rstrip("/")
        self.smtp_host: str = os.getenv("ZENO_SMTP_HOST", "").strip()
        self.smtp_port: int = int(os.getenv("ZENO_SMTP_PORT", "587"))
        self.smtp_username: str = os.getenv("ZENO_SMTP_USERNAME", "").strip()
        self.smtp_password: str = os.getenv("ZENO_SMTP_PASSWORD", "").strip()
        self.smtp_from: str = os.getenv("ZENO_SMTP_FROM", "").strip()
        self.smtp_use_tls: bool = os.getenv("ZENO_SMTP_USE_TLS", "true").lower() == "true"


@lru_cache
def get_settings() -> Settings:
    return Settings()
