"""Phase 3.1 Redis 7 Distributed Rate-Limiting & Health Verification Tests.

NOTE: When Docker / redis-server are unavailable in the local environment, these
tests spin up a real loopback TCP RESP2 server implementing AUTH, SELECT, PING,
and atomic EVAL sliding-window accounting to verify ZENO's wire protocol,
disconnection handling, concurrency safety, health reporting, and secret safety.
This is NOT a substitute for live Redis 7 container integration testing in CI/staging.
"""
from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TMP_DIR = Path(tempfile.mkdtemp(prefix="zeno_redis_test_"))
os.environ["ZENO_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'redis_test.db').as_posix()}"
os.environ["ZENO_STORAGE_DIR"] = str(TMP_DIR / "storage")
os.environ["ZENO_JWT_SECRET"] = "isolated-redis-phase31-secret-key-0123456789abcdef"
os.environ["ZENO_ENV"] = "development"
os.environ["ZENO_COOKIE_SECURE"] = "false"
os.environ["ZENO_REDIS_URL"] = ""
os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ZENO_LOCAL_LLM_BASE_URL"):
    os.environ[k] = ""

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limiter import DistributedRateLimiter, MinimalRedisClient, rate_limiter
from app.main import app


class MockResp2Server:
    """Thread-safe loopback RESP2 server supporting AUTH, SELECT, PING, and EVAL."""

    def __init__(self, *, required_password: str | None = None, required_user: str | None = None) -> None:
        self.required_password = required_password
        self.required_user = required_user
        self._lock = threading.Lock()
        self._windows: dict[tuple[int, str], list[tuple[int, str]]] = {}
        self.eval_count = 0
        self.selected_dbs: list[int] = []
        self.auth_ok_count = 0
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(64)
        self._srv.settimeout(0.2)
        self.port = self._srv.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> "MockResp2Server":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        self._thread.join(timeout=2)

    def _read_cmd(self, sf):
        line = sf.readline()
        if not line or not line.startswith(b"*"):
            return None
        n = int(line[1:].strip())
        args = []
        for _ in range(n):
            bl = sf.readline()
            length = int(bl[1:].strip())
            data = sf.read(length + 2)[:length]
            args.append(data.decode("utf-8", errors="replace"))
        return args

    def _handle_conn(self, conn: socket.socket) -> None:
        authed = self.required_password is None
        db_idx = 0
        with conn:
            sf = conn.makefile("rb")
            try:
                while not self._stop.is_set():
                    cmd = self._read_cmd(sf)
                    if not cmd:
                        break
                    op = cmd[0].upper()
                    if op == "AUTH":
                        if len(cmd) == 3:
                            ok = (cmd[1] == self.required_user and cmd[2] == self.required_password)
                        elif len(cmd) == 2:
                            ok = (cmd[1] == self.required_password)
                        else:
                            ok = False
                        if ok:
                            authed = True
                            with self._lock:
                                self.auth_ok_count += 1
                            conn.sendall(b"+OK\r\n")
                        else:
                            conn.sendall(b"-WRONGPASS invalid username-password pair\r\n")
                    elif not authed:
                        conn.sendall(b"-NOAUTH Authentication required.\r\n")
                    elif op == "SELECT":
                        db_idx = int(cmd[1])
                        with self._lock:
                            self.selected_dbs.append(db_idx)
                        conn.sendall(b"+OK\r\n")
                    elif op == "PING":
                        conn.sendall(b"+PONG\r\n")
                    elif op == "EVAL":
                        # EVAL <script> <numkeys> <key> <now_ms> <window_ms> <limit> <member>
                        key = cmd[3]
                        now_ms = int(cmd[4])
                        window_ms = int(cmd[5])
                        limit = int(cmd[6])
                        member = cmd[7]
                        with self._lock:
                            self.eval_count += 1
                            bucket = self._windows.setdefault((db_idx, key), [])
                            cutoff = now_ms - window_ms
                            bucket[:] = [(ts, m) for ts, m in bucket if ts > cutoff]
                            if len(bucket) >= limit:
                                conn.sendall(b":0\r\n")
                            else:
                                bucket.append((now_ms, member))
                                conn.sendall(b":1\r\n")
                    else:
                        conn.sendall(b"-ERR unsupported command\r\n")
            finally:
                sf.close()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_conn, args=(conn,), daemon=True)
            t.start()


@pytest.fixture(autouse=True)
def _reset_state():
    os.environ["ZENO_REDIS_URL"] = ""
    os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
    os.environ["ZENO_RATE_LIMIT_AUTH_PER_MIN"] = "30"
    os.environ["ZENO_RATE_LIMIT_RESET_PER_MIN"] = "10"
    get_settings.cache_clear()
    rate_limiter.reset_local()
    yield
    os.environ["ZENO_REDIS_URL"] = ""
    os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
    os.environ["ZENO_RATE_LIMIT_AUTH_PER_MIN"] = "30"
    os.environ["ZENO_RATE_LIMIT_RESET_PER_MIN"] = "10"
    get_settings.cache_clear()
    rate_limiter.reset_local()


def test_redis_auth_select_ping_and_distributed_shared_limit():
    secret = "TestOnlyRedisPass_987654"
    srv = MockResp2Server(required_user="zenouser", required_password=secret).start()
    try:
        url = f"redis://zenouser:{secret}@127.0.0.1:{srv.port}/2"
        cli = MinimalRedisClient(url)
        assert cli.ping() is True
        assert 2 in srv.selected_dbs
        assert srv.auth_ok_count >= 1

        # Simulate TWO separate backend worker processes sharing one Redis server
        os.environ["ZENO_REDIS_URL"] = url
        os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
        get_settings.cache_clear()
        worker_a = DistributedRateLimiter()
        worker_b = DistributedRateLimiter()

        worker_a.check("shared_ip", 3, 60)
        worker_b.check("shared_ip", 3, 60)
        worker_a.check("shared_ip", 3, 60)
        with pytest.raises(HTTPException) as exc:
            worker_b.check("shared_ip", 3, 60)
        assert exc.value.status_code == 429

        # Health endpoint reports Redis connected and NEVER leaks password/URL
        with TestClient(app) as client:
            h = client.get("/api/v1/health")
            assert h.status_code == 200
            data = h.json()
            assert data["status"] == "ok"
            assert data["backend_available"] is True
            assert data["database_connected"] is True
            assert data["redis"] == {"configured": True, "connected": True, "status": "healthy"}
            assert data["rate_limiting"]["backend"] == "redis"
            assert data["rate_limiting"]["distributed"] is True
            assert secret not in h.text
            assert "zenouser" not in h.text
            assert f"127.0.0.1:{srv.port}" not in h.text
    finally:
        srv.stop()


def test_redis_concurrent_sliding_window_enforces_exact_limit():
    srv = MockResp2Server().start()
    try:
        os.environ["ZENO_REDIS_URL"] = f"redis://127.0.0.1:{srv.port}/0"
        os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
        get_settings.cache_clear()
        limiter = DistributedRateLimiter()
        barrier = threading.Barrier(12, timeout=5)

        def _hit(_i: int) -> int:
            barrier.wait()
            try:
                limiter.check("concurrent_key", 5, 60)
                return 200
            except HTTPException as exc:
                return exc.status_code

        with ThreadPoolExecutor(max_workers=12) as pool:
            codes = list(pool.map(_hit, range(12)))

        assert codes.count(200) == 5, codes
        assert codes.count(429) == 7, codes
    finally:
        srv.stop()


def test_redis_disconnection_strict_503_and_dev_fallback():
    srv = MockResp2Server().start()
    port = srv.port
    os.environ["ZENO_REDIS_URL"] = f"redis://127.0.0.1:{port}/0"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
    get_settings.cache_clear()
    limiter = DistributedRateLimiter()
    limiter.check("pre_disconnect", 5, 60)
    assert limiter.status(probe=False)["distributed"] is True

    # Simulate abrupt Redis outage
    srv.stop()
    time.sleep(0.05)

    # Strict production mode MUST fail closed with 503
    with pytest.raises(HTTPException) as exc:
        limiter.check("post_disconnect", 5, 60)
    assert exc.value.status_code == 503
    st_strict = limiter.status(probe=False)
    assert st_strict["distributed"] is False
    assert st_strict["status"] == "unhealthy"
    assert st_strict["backend"] == "redis_unavailable"

    # Health endpoint reports degraded & redis disconnected without leaking URL
    with TestClient(app) as client:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        data = h.json()
        assert data["status"] == "degraded"
        assert data["redis"]["configured"] is True
        assert data["redis"]["connected"] is False
        assert f"127.0.0.1:{port}" not in h.text

    # Development fallback mode degrades explicitly with warning
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
    os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
    get_settings.cache_clear()
    dev_limiter = DistributedRateLimiter()
    dev_limiter.check("dev_key", 1, 60)
    with pytest.raises(HTTPException) as exc429:
        dev_limiter.check("dev_key", 1, 60)
    assert exc429.value.status_code == 429
    st_dev = dev_limiter.status(probe=False)
    assert st_dev["distributed"] is False
    assert st_dev["backend"] == "in_memory_fallback"
    assert st_dev["status"] == "degraded_fallback"
    assert st_dev["warning"]


def test_sensitive_endpoints_protected_by_redis_429():
    srv = MockResp2Server().start()
    try:
        os.environ["ZENO_REDIS_URL"] = f"redis://127.0.0.1:{srv.port}/0"
        os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
        os.environ["ZENO_RATE_LIMIT_AUTH_PER_MIN"] = "2"
        os.environ["ZENO_RATE_LIMIT_RESET_PER_MIN"] = "2"
        get_settings.cache_clear()
        rate_limiter.reset_local()

        with TestClient(app) as client:
            # Login / Register share auth IP bucket (limit 2)
            assert client.post("/api/v1/auth/login", json={"email": "a@b.test", "password": "wrong"}).status_code == 401
            assert client.post("/api/v1/auth/register", json={"email": "bad", "password": "StrongPassword123!", "full_name": "Bad", "accept_terms": True}).status_code == 400
            assert client.post("/api/v1/auth/login", json={"email": "a@b.test", "password": "wrong"}).status_code == 429

            # Password reset IP bucket (limit 2)
            assert client.post("/api/v1/auth/forgot-password", json={"email": "nobody@zeno.test"}).status_code == 200
            assert client.post("/api/v1/auth/forgot-password", json={"email": "nobody@zeno.test"}).status_code == 200
            assert client.post("/api/v1/auth/forgot-password", json={"email": "nobody@zeno.test"}).status_code == 429
    finally:
        srv.stop()


def test_docker_compose_redis7_hardened_config():
    compose = (BACKEND_ROOT.parent / "docker-compose.yml").read_text(encoding="utf-8")
    assert "image: redis:7-alpine" in compose
    assert "zeno_redis_data:/data" in compose
    assert "--appendonly yes" in compose
    assert "redis-cli ping" in compose
    assert "internal: true" in compose
    assert "ZENO_REDIS_URL: ${ZENO_REDIS_URL:-redis://redis:6379/0}" in compose
    assert "localhost:6379" not in compose and "127.0.0.1:6379" not in compose
    redis_block = compose.split("redis:\n", 1)[1].split("\n  backend:", 1)[0]
    db_block = compose.split("db:\n", 1)[1].split("\n  redis:", 1)[0]
    assert "ports:" not in redis_block
    assert "ports:" not in db_block
    assert "--requirepass" in redis_block and "REDIS_PASSWORD" in redis_block
