from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Response, status

from app.core.config import get_settings
from app.core.rate_limiter import rate_limiter, revocation_store  # noqa: F401 — re-exported for compatibility

settings = get_settings()

# --- Password hashing (scrypt via Python stdlib — zero native C deps) ---
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_DKLEN
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${base64.b64encode(salt).decode()}${base64.b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_b64, key_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(key_b64)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


# --- RFC 7519 HS256 JWT (stdlib hmac/hashlib/base64) ---
def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    user_id: str,
    role: str,
    institution_id: str | None = None,
    expires_minutes: int | None = None,
) -> str:
    now = int(time.time())
    ttl = (expires_minutes or settings.access_token_expire_minutes) * 60
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "role": role,
        "institution_id": institution_id,
        "iat": now,
        "exp": now + ttl,
        "jti": str(uuid.uuid4()),
        "iss": "zeno-api",
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            raise ValueError("Unsupported algorithm")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(
            settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid signature")
        payload = json.loads(_b64url_decode(payload_b64))
        if payload.get("iss") != "zeno-api":
            raise ValueError("Invalid issuer")
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        if not payload.get("sub"):
            raise ValueError("Missing subject")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def generate_refresh_token() -> tuple[str, str, datetime]:
    raw = secrets.token_urlsafe(48)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    expires = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    return raw, digest, expires


def generate_reset_token(expire_minutes: int | None = None) -> tuple[str, str, datetime]:
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    ttl = expire_minutes if expire_minutes is not None else settings.password_reset_expire_minutes
    expires = datetime.now(timezone.utc) + timedelta(minutes=max(5, ttl))
    return raw, digest, expires


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def _cookie_common_kwargs() -> dict:
    s = get_settings()
    kwargs: dict = {
        "secure": s.cookie_secure,
        "samesite": s.cookie_samesite,
    }
    if s.cookie_domain:
        kwargs["domain"] = s.cookie_domain
    return kwargs


def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    s = get_settings()
    response.set_cookie(
        key=s.cookie_csrf_name,
        value=csrf_token,
        httponly=False,  # Readable by SPA JS for double-submit X-CSRF-Token header
        path="/",
        max_age=s.refresh_token_expire_days * 86400,
        **_cookie_common_kwargs(),
    )


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str | None = None,
) -> str:
    s = get_settings()
    common = _cookie_common_kwargs()
    response.set_cookie(
        key=s.cookie_access_name,
        value=access_token,
        httponly=True,
        path="/api",
        max_age=s.access_token_expire_minutes * 60,
        **common,
    )
    response.set_cookie(
        key=s.cookie_refresh_name,
        value=refresh_token,
        httponly=True,
        path="/api/v1/auth",
        max_age=s.refresh_token_expire_days * 86400,
        **common,
    )
    csrf = csrf_token or generate_csrf_token()
    set_csrf_cookie(response, csrf)
    return csrf


def clear_auth_cookies(response: Response) -> None:
    s = get_settings()
    common = _cookie_common_kwargs()
    response.delete_cookie(
        key=s.cookie_access_name,
        path="/api",
        httponly=True,
        **common,
    )
    response.delete_cookie(
        key=s.cookie_refresh_name,
        path="/api/v1/auth",
        httponly=True,
        **common,
    )
    response.delete_cookie(
        key=s.cookie_csrf_name,
        path="/",
        httponly=False,
        **common,
    )


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_uuid() -> str:
    return str(uuid.uuid4())
