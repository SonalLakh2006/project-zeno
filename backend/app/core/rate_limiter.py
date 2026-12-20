"""Distributed Redis-backed sliding-window rate limiter with explicit fallback.

Uses Python's standard library (socket + ssl) to speak RESP2 directly with Redis
(`redis://` and `rediss://`) so no extra third-party dependency is required.

Integrity rule: NEVER silently claim distributed protection when falling back
to in-memory limiting. `status()` always reports the actual active backend.
"""
from __future__ import annotations

import logging
import socket
import ssl
import threading
import time
import uuid
from collections import defaultdict, deque
from urllib.parse import unquote, urlparse

from fastapi import HTTPException, status

from app.core.config import get_settings

logger = logging.getLogger("zeno.rate_limiter")

# Atomic Redis sliding-window script using sorted set (scores = unix ms).
# Returns 1 if allowed, 0 if rate-limited.
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window_ms)
local count = redis.call('ZCARD', key)
if count >= limit then
    return 0
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window_ms + 1000)
return 1
"""


class InMemorySlidingWindowLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets[key]
            while bucket and now - bucket[0] > window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait a moment and try again.",
                )
            bucket.append(now)


def _resp_encode(*parts: str | int | bytes) -> bytes:
    chunks = [f"*{len(parts)}\r\n".encode("ascii")]
    for p in parts:
        raw = p if isinstance(p, bytes) else str(p).encode("utf-8")
        chunks.append(f"${len(raw)}\r\n".encode("ascii"))
        chunks.append(raw + b"\r\n")
    return b"".join(chunks)


def _resp_read_line(sock_file) -> bytes:
    line = sock_file.readline()
    if not line:
        raise ConnectionError("Redis connection closed unexpectedly")
    return line.rstrip(b"\r\n")


def _resp_read_value(sock_file):
    line = _resp_read_line(sock_file)
    if not line:
        raise ConnectionError("Empty RESP response")
    prefix = chr(line[0])
    rest = line[1:]
    if prefix == "+":
        return rest.decode("utf-8", errors="replace")
    if prefix == "-":
        raise RuntimeError(f"Redis error: {rest.decode('utf-8', errors='replace')}")
    if prefix == ":":
        return int(rest)
    if prefix == "$":
        length = int(rest)
        if length < 0:
            return None
        data = sock_file.read(length + 2)
        return data[:length]
    if prefix == "*":
        count = int(rest)
        if count < 0:
            return None
        return [_resp_read_value(sock_file) for _ in range(count)]
    raise RuntimeError(f"Unsupported RESP prefix: {prefix!r}")


class MinimalRedisClient:
    """Tiny stateless RESP2 client for atomic rate-limit checks & health pings."""

    def __init__(self, url: str, timeout: float = 1.5) -> None:
        self.url = url
        self.timeout = timeout
        parsed = urlparse(url)
        if parsed.scheme not in {"redis", "rediss"}:
            raise ValueError(f"Unsupported Redis scheme: {parsed.scheme}")
        self.use_tls = parsed.scheme == "rediss"
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 6379
        self.username = unquote(parsed.username) if parsed.username else None
        self.password = unquote(parsed.password) if parsed.password else None
        db_str = (parsed.path or "").lstrip("/")
        self.db = int(db_str) if db_str.isdigit() else 0

    def _connect(self):
        raw_sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        raw_sock.settimeout(self.timeout)
        if self.use_tls:
            ctx = ssl.create_default_context()
            raw_sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
        sock_file = raw_sock.makefile("rb")
        try:
            if self.password is not None:
                if self.username:
                    raw_sock.sendall(_resp_encode("AUTH", self.username, self.password))
                else:
                    raw_sock.sendall(_resp_encode("AUTH", self.password))
                _resp_read_value(sock_file)
            if self.db:
                raw_sock.sendall(_resp_encode("SELECT", self.db))
                _resp_read_value(sock_file)
            return raw_sock, sock_file
        except Exception:
            sock_file.close()
            raw_sock.close()
            raise

    def ping(self) -> bool:
        sock, sf = self._connect()
        try:
            sock.sendall(_resp_encode("PING"))
            res = _resp_read_value(sf)
            return str(res).upper() == "PONG"
        finally:
            sf.close()
            sock.close()

    def sliding_window_allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now_ms = int(time.time() * 1000)
        window_ms = int(window_seconds * 1000)
        member = f"{now_ms}-{uuid.uuid4().hex[:12]}"
        sock, sf = self._connect()
        try:
            sock.sendall(
                _resp_encode(
                    "EVAL",
                    _SLIDING_WINDOW_LUA,
                    1,
                    f"zeno:rl:{key}",
                    now_ms,
                    window_ms,
                    limit,
                    member,
                )
            )
            allowed = _resp_read_value(sf)
            return int(allowed) == 1
        finally:
            sf.close()
            sock.close()

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        sock, sf = self._connect()
        try:
            sock.sendall(_resp_encode("SETEX", key, max(1, int(ttl_seconds)), value))
            _resp_read_value(sf)
        finally:
            sf.close()
            sock.close()

    def mget(self, *keys: str) -> list[str | None]:
        sock, sf = self._connect()
        try:
            sock.sendall(_resp_encode("MGET", *keys))
            raw = _resp_read_value(sf)
            if not isinstance(raw, list):
                return [None] * len(keys)
            return [v.decode("utf-8", errors="replace") if isinstance(v, bytes) else (str(v) if v is not None else None) for v in raw]
        finally:
            sf.close()
            sock.close()


class DistributedRateLimiter:
    """Uses Redis when configured & reachable; explicitly flags in-memory fallback."""

    def __init__(self) -> None:
        self._local = InMemorySlidingWindowLimiter()
        self._last_redis_ok: bool | None = None
        self._last_error: str | None = None
        self._warned_fallback: bool = False
        self._last_check_ts: float = 0.0

    @property
    def _buckets(self) -> dict[str, deque[float]]:
        """Expose local fallback buckets for isolated test cleanup."""
        return self._local._buckets

    def reset_local(self) -> None:
        self._local._buckets.clear()
        self._last_redis_ok = None
        self._last_error = None
        self._warned_fallback = False
        self._last_check_ts = 0.0

    def _client(self) -> MinimalRedisClient | None:
        s = get_settings()
        if s.rate_limit_backend == "memory" or not s.redis_url:
            return None
        return MinimalRedisClient(s.redis_url)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        s = get_settings()
        client = self._client()
        if client is None:
            if s.rate_limit_backend == "redis" or s.rate_limit_strict_redis:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Distributed rate limiter (Redis) is required but not configured.",
                )
            self._last_redis_ok = False
            if not self._warned_fallback:
                self._warned_fallback = True
                logger.warning(
                    "Rate limiter running in SINGLE-NODE IN-MEMORY fallback mode (ZENO_REDIS_URL not configured). "
                    "Do NOT rely on this for multi-worker/distributed production protection."
                )
            self._local.check(key, limit, window_seconds)
            return

        try:
            allowed = client.sliding_window_allow(key, limit, window_seconds)
            self._last_redis_ok = True
            self._last_error = None
            self._last_check_ts = time.monotonic()
            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait a moment and try again.",
                )
        except HTTPException:
            raise
        except Exception as exc:
            self._last_redis_ok = False
            self._last_error = type(exc).__name__
            self._last_check_ts = time.monotonic()
            if s.rate_limit_strict_redis or s.rate_limit_backend == "redis":
                logger.error("Redis rate limiter unavailable (%s); failing closed (503).", type(exc).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Rate limiting service temporarily unavailable.",
                ) from exc
            if not self._warned_fallback:
                self._warned_fallback = True
                logger.warning(
                    "Redis rate limiter unreachable (%s); degrading to single-node in-memory fallback.",
                    type(exc).__name__,
                )
            self._local.check(key, limit, window_seconds)

    def status(self, probe: bool = False) -> dict:
        s = get_settings()
        configured = bool(s.redis_url) and s.rate_limit_backend != "memory"
        redis_ok = bool(self._last_redis_ok) if self._last_redis_ok is not None else False
        if probe and configured:
            # Avoid excessive probing under heavy health-check scraping (1s freshness window)
            if self._last_check_ts == 0.0 or (time.monotonic() - self._last_check_ts) >= 1.0:
                try:
                    client = MinimalRedisClient(s.redis_url)
                    redis_ok = client.ping()
                    self._last_redis_ok = redis_ok
                    self._last_error = None if redis_ok else "ping_failed"
                except Exception as exc:
                    redis_ok = False
                    self._last_redis_ok = False
                    self._last_error = type(exc).__name__
                finally:
                    self._last_check_ts = time.monotonic()

        if configured and redis_ok:
            return {
                "backend": "redis",
                "status": "healthy",
                "distributed": True,
                "configured": True,
                "redis_reachable": True,
                "strict_mode": s.rate_limit_strict_redis,
                "warning": None,
            }
        if configured and (s.rate_limit_strict_redis or s.rate_limit_backend == "redis"):
            return {
                "backend": "redis_unavailable",
                "status": "unhealthy",
                "distributed": False,
                "configured": True,
                "redis_reachable": False,
                "strict_mode": s.rate_limit_strict_redis,
                "warning": f"Redis is unreachable ({self._last_error or 'unprobed'}); strict mode fails closed (503).",
            }
        return {
            "backend": "in_memory_fallback",
            "status": "degraded_fallback" if configured else "not_configured",
            "distributed": False,
            "configured": configured,
            "redis_reachable": False,
            "strict_mode": s.rate_limit_strict_redis,
            "warning": (
                "Redis is not configured; using single-node in-memory fallback (not distributed)."
                if not configured
                else f"Redis is unreachable ({self._last_error or 'unprobed'}); using single-node in-memory fallback."
            ),
        }


rate_limiter = DistributedRateLimiter()


class AccessTokenRevocationStore:
    """TTL-aligned JTI & user-wide access-token revocation store.

    Uses Redis (`SETEX` / `MGET`) when configured so revocation is distributed across
    all workers with zero extra database lookups per request. Falls back explicitly
    to a thread-safe in-memory dict in single-node development mode.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revoked_jtis: dict[str, float] = {}
        self._revoked_users_before: dict[str, tuple[int, float]] = {}

    def reset_local(self) -> None:
        with self._lock:
            self._revoked_jtis.clear()
            self._revoked_users_before.clear()

    def _prune_local(self, now: float) -> None:
        expired_j = [k for k, exp in self._revoked_jtis.items() if exp <= now]
        for k in expired_j:
            self._revoked_jtis.pop(k, None)
        expired_u = [k for k, (_ts, exp) in self._revoked_users_before.items() if exp <= now]
        for k in expired_u:
            self._revoked_users_before.pop(k, None)

    def _client(self) -> MinimalRedisClient | None:
        s = get_settings()
        if s.rate_limit_backend == "memory" or not s.redis_url:
            return None
        return MinimalRedisClient(s.redis_url)

    def revoke_jti(self, jti: str, ttl_seconds: int) -> None:
        if not jti:
            return
        ttl = max(1, int(ttl_seconds))
        s = get_settings()
        client = self._client()
        if client is not None:
            try:
                client.setex(f"zeno:rev:jti:{jti}", ttl, "1")
                return
            except Exception as exc:
                if s.rate_limit_strict_redis or s.rate_limit_backend == "redis":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Session revocation store temporarily unavailable.",
                    ) from exc
                logger.warning("Redis JTI revocation failed (%s); falling back to local memory.", type(exc).__name__)
        with self._lock:
            now = time.time()
            self._prune_local(now)
            self._revoked_jtis[jti] = now + ttl

    def revoke_user_before(self, user_id: str, ttl_seconds: int, cutoff_unix: int | None = None) -> None:
        if not user_id:
            return
        ttl = max(1, int(ttl_seconds))
        cutoff = int(time.time()) if cutoff_unix is None else int(cutoff_unix)
        s = get_settings()
        client = self._client()
        if client is not None:
            try:
                client.setex(f"zeno:rev:user:{user_id}", ttl, str(cutoff))
                return
            except Exception as exc:
                if s.rate_limit_strict_redis or s.rate_limit_backend == "redis":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Session revocation store temporarily unavailable.",
                    ) from exc
                logger.warning("Redis user revocation failed (%s); falling back to local memory.", type(exc).__name__)
        with self._lock:
            now = time.time()
            self._prune_local(now)
            self._revoked_users_before[user_id] = (cutoff, now + ttl)

    def is_revoked(self, jti: str | None, user_id: str, issued_at: int) -> bool:
        s = get_settings()
        client = self._client()
        if client is not None:
            try:
                keys = [f"zeno:rev:user:{user_id}"]
                if jti:
                    keys.append(f"zeno:rev:jti:{jti}")
                vals = client.mget(*keys)
                user_val = vals[0]
                if user_val is not None and int(issued_at) <= int(user_val):
                    return True
                if jti and len(vals) > 1 and vals[1] is not None:
                    return True
                return False
            except Exception as exc:
                if s.rate_limit_strict_redis or s.rate_limit_backend == "redis":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Session revocation check temporarily unavailable.",
                    ) from exc
                logger.warning("Redis revocation check failed (%s); checking local fallback.", type(exc).__name__)
        with self._lock:
            now = time.time()
            self._prune_local(now)
            if jti and jti in self._revoked_jtis:
                return True
            u_entry = self._revoked_users_before.get(user_id)
            if u_entry and int(issued_at) <= u_entry[0]:
                return True
            return False


revocation_store = AccessTokenRevocationStore()
