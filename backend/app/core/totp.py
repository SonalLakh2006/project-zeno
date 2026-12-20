"""Pure-stdlib RFC 6238 TOTP & single-use recovery code helpers.

Zero third-party dependencies. Compatible with Google Authenticator, Authy,
1Password, Bitwarden, and any standard RFC 6238 authenticator app.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret() -> str:
    """Return a 160-bit Base32-encoded secret (unpadded)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_b32(secret: str) -> bytes:
    cleaned = "".join(secret.strip().upper().split())
    pad = "=" * (-len(cleaned) % 8)
    return base64.b32decode(cleaned + pad, casefold=True)


def hotp(secret: str, counter: int, digits: int = 6) -> str:
    key = _decode_b32(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return f"{code_int:0{digits}d}"


def totp_step(now: float | None = None, period: int = 30) -> int:
    return int((time.time() if now is None else now) // period)


def totp_code(secret: str, now: float | None = None, period: int = 30, digits: int = 6) -> str:
    return hotp(secret, totp_step(now, period), digits)


def verify_totp(
    secret: str,
    code: str,
    *,
    last_step: int | None = None,
    window: int = 1,
    now: float | None = None,
    period: int = 30,
) -> tuple[bool, int | None]:
    """Verify a 6-digit TOTP code with ±window step tolerance and replay protection."""
    cleaned = "".join(c for c in (code or "") if c.isdigit())
    if len(cleaned) != 6:
        return False, None
    current = totp_step(now, period)
    for delta in range(-window, window + 1):
        step = current + delta
        if step < 0:
            continue
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(hotp(secret, step), cleaned):
            return True, step
    return False, None


def build_otpauth_uri(secret: str, account_email: str, issuer: str = "ZENO") -> str:
    label = quote(f"{issuer}:{account_email}", safe=":")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def generate_recovery_codes(count: int = 8) -> tuple[list[str], list[str]]:
    """Generate human-readable single-use recovery codes and their SHA-256 hashes."""
    plain: list[str] = []
    hashed: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()
        formatted = f"{raw[:4]}-{raw[4:]}"
        plain.append(formatted)
        hashed.append(hash_recovery_code(formatted))
    return plain, hashed


def hash_recovery_code(code: str) -> str:
    normalized = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_and_consume_recovery_code(code: str, stored_hashes: list[str]) -> tuple[bool, list[str]]:
    """Constant-time check against stored SHA-256 hashes; removes matched hash (single-use)."""
    target = hash_recovery_code(code)
    matched_idx = None
    for idx, h in enumerate(stored_hashes or []):
        if hmac.compare_digest(str(h), target):
            matched_idx = idx
    if matched_idx is None:
        return False, list(stored_hashes or [])
    remaining = [h for i, h in enumerate(stored_hashes) if i != matched_idx]
    return True, remaining
