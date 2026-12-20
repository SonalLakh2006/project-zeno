"""Phase 2 Production Security Hardening Test Suite for Project ZENO.

Tests strictly against an isolated temporary SQLite database and temp storage.
Never touches backend/zeno.db, never sends real emails, never exposes secrets.
"""
from __future__ import annotations

import hashlib
import os
import socket
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

TMP_DIR = Path(tempfile.mkdtemp(prefix="zeno_sec_p2_"))
os.environ["ZENO_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'sec_p2.db').as_posix()}"
os.environ["ZENO_STORAGE_DIR"] = str(TMP_DIR / "storage")
os.environ["ZENO_JWT_SECRET"] = "isolated-phase2-security-secret-key-0123456789abcdef"
os.environ["ZENO_ENV"] = "development"
os.environ["ZENO_COOKIE_SECURE"] = "false"
os.environ["ZENO_REDIS_URL"] = ""
os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
os.environ["ZENO_SMTP_HOST"] = ""
os.environ["ZENO_SMTP_FROM"] = ""
os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "false"
for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ZENO_LOCAL_LLM_BASE_URL"):
    os.environ[k] = ""

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.rate_limiter import DistributedRateLimiter, rate_limiter
from app.core.security import hash_token, set_auth_cookies
from app.main import app
from app.models.core_models import PasswordResetToken, RefreshToken, User


@pytest.fixture(autouse=True)
def _reset_env_and_limiter():
    os.environ["ZENO_REDIS_URL"] = ""
    os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
    os.environ["ZENO_COOKIE_SECURE"] = "false"
    os.environ["ZENO_ENV"] = "development"
    get_settings.cache_clear()
    rate_limiter.reset_local()
    yield
    get_settings.cache_clear()
    rate_limiter.reset_local()


def _new_client() -> TestClient:
    return TestClient(app)


def _register_web(client: TestClient, email: str, name: str = "Web User", role: str = "student"):
    r = client.post(
        "/api/v1/auth/register",
        headers={"X-Zeno-Client": "web"},
        json={
            "email": email,
            "password": "StrongPhase2Password123!",
            "full_name": name,
            "role": role,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    return r


def test_cookie_auth_flags_and_no_tokens_in_web_body():
    with _new_client() as client:
        r = _register_web(client, "cookie.u1@zeno.test", name="Cookie One")
        body = r.json()
        # Web clients must NOT receive raw JWTs in JSON body
        assert "access_token" not in body
        assert "refresh_token" not in body
        assert body["token_type"] == "cookie"
        assert body["csrf_token"]

        set_cookies = [h.lower() for h in r.headers.get_list("set-cookie")]
        access_hdr = next(h for h in set_cookies if h.startswith("zeno_access_token="))
        refresh_hdr = next(h for h in set_cookies if h.startswith("zeno_refresh_token="))
        csrf_hdr = next(h for h in set_cookies if h.startswith("zeno_csrf_token="))

        assert "httponly" in access_hdr and "samesite=lax" in access_hdr and "path=/api" in access_hdr
        assert "httponly" in refresh_hdr and "samesite=lax" in refresh_hdr and "path=/api/v1/auth" in refresh_hdr
        assert "httponly" not in csrf_hdr and "samesite=lax" in csrf_hdr

        # Cookie alone authenticates GET /auth/me
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "cookie.u1@zeno.test"

    # Production cookie config MUST set Secure attribute
    os.environ["ZENO_ENV"] = "production"
    os.environ["ZENO_COOKIE_SECURE"] = ""
    get_settings.cache_clear()
    resp = Response()
    set_auth_cookies(resp, "acc", "ref", "csrf")
    hdrs = [h.lower() for h in resp.headers.getlist("set-cookie")]
    assert len(hdrs) == 3
    assert all("secure" in h for h in hdrs)


def test_csrf_protection_enforced_for_cookie_sessions_only():
    with _new_client() as client:
        r = _register_web(client, "csrf.u1@zeno.test", name="Csrf User")
        csrf = r.cookies.get("zeno_csrf_token") or r.json()["csrf_token"]

        # Missing CSRF header -> 403
        bad1 = client.post("/api/v1/mentor/conversations", json={"title": "Blocked"})
        assert bad1.status_code == 403

        # Wrong CSRF header -> 403
        bad2 = client.post(
            "/api/v1/mentor/conversations",
            headers={"X-CSRF-Token": "wrong-csrf-token"},
            json={"title": "Blocked"},
        )
        assert bad2.status_code == 403

        # Cross-origin Origin header -> 403 even with matching CSRF
        bad3 = client.post(
            "/api/v1/mentor/conversations",
            headers={"X-CSRF-Token": csrf, "Origin": "https://attacker.example"},
            json={"title": "Blocked"},
        )
        assert bad3.status_code == 403

        # Matching CSRF header -> 201
        ok = client.post(
            "/api/v1/mentor/conversations",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Allowed Conv"},
        )
        assert ok.status_code == 201, ok.text

        # Cookie-authenticated refresh and logout also require CSRF
        assert client.post("/api/v1/auth/refresh", json={}).status_code == 403
        assert client.post("/api/v1/auth/logout", json={}).status_code == 403
        ref = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}, json={})
        assert ref.status_code == 200
        new_csrf = ref.cookies.get("zeno_csrf_token") or ref.json()["csrf_token"]
        assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": new_csrf}, json={}).status_code == 200

    # Bearer-header API clients remain exempt from CSRF
    with _new_client() as api_client:
        reg = api_client.post(
            "/api/v1/auth/register",
            json={"email": "api.bearer@zeno.test", "password": "StrongPhase2Password123!", "full_name": "API User", "accept_terms": True},
        )
        assert reg.status_code == 201
        tok = reg.json()["access_token"]
        api_client.cookies.clear()
        ok_bearer = api_client.post(
            "/api/v1/mentor/conversations",
            headers={"Authorization": f"Bearer {tok}"},
            json={"title": "Bearer Conv"},
        )
        assert ok_bearer.status_code == 201


def test_refresh_token_rotation_revocation_reuse_and_logout_all():
    with _new_client() as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "revoke.u1@zeno.test", "password": "StrongPhase2Password123!", "full_name": "Revoke User", "accept_terms": True},
        ).json()
        rt1 = reg["refresh_token"]
        client.cookies.clear()

        # Rotate rt1 -> rt2
        r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
        assert r2.status_code == 200
        rt2 = r2.json()["refresh_token"]
        assert rt2 != rt1
        client.cookies.clear()

        # Presenting revoked rt1 triggers REUSE DETECTION and kills rt2 too!
        reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
        assert reuse.status_code == 401
        assert "reuse" in reuse.json()["detail"].lower()

        # rt2 from the same compromised family must now be rejected
        after_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": rt2})
        assert after_reuse.status_code == 401

        # Expired refresh token rejected
        l_exp = client.post("/api/v1/auth/login", json={"email": "revoke.u1@zeno.test", "password": "StrongPhase2Password123!"}).json()
        rt_exp = l_exp["refresh_token"]
        client.cookies.clear()
        with SessionLocal() as db:
            row = db.query(RefreshToken).filter_by(token_hash=hash_token(rt_exp)).first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt_exp}).status_code == 401

        # Logout invalidates refresh token
        l_out = client.post("/api/v1/auth/login", json={"email": "revoke.u1@zeno.test", "password": "StrongPhase2Password123!"}).json()
        client.cookies.clear()
        assert client.post("/api/v1/auth/logout", json={"refresh_token": l_out["refresh_token"]}).status_code == 200
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": l_out["refresh_token"]}).status_code == 401

        # logout-all invalidates multiple active sessions
        s1 = client.post("/api/v1/auth/login", json={"email": "revoke.u1@zeno.test", "password": "StrongPhase2Password123!"}).json()
        s2 = client.post("/api/v1/auth/login", json={"email": "revoke.u1@zeno.test", "password": "StrongPhase2Password123!"}).json()
        client.cookies.clear()
        la = client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {s1['access_token']}"})
        assert la.status_code == 200 and la.json()["revoked_tokens"] >= 2
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": s1["refresh_token"]}).status_code == 401
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": s2["refresh_token"]}).status_code == 401


def _start_mock_resp_server(limit_per_key: int = 2):
    """Minimal loopback RESP2 server supporting PING and EVAL for rate-limit testing."""
    counts: dict[str, int] = {}
    stop_event = threading.Event()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    srv.settimeout(0.2)
    port = srv.getsockname()[1]

    def read_cmd(sf):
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

    def loop():
        while not stop_event.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                sf = conn.makefile("rb")
                cmd = read_cmd(sf)
                if not cmd:
                    continue
                op = cmd[0].upper()
                if op == "PING":
                    conn.sendall(b"+PONG\r\n")
                elif op == "EVAL":
                    key = cmd[3]
                    counts[key] = counts.get(key, 0) + 1
                    allowed = 1 if counts[key] <= limit_per_key else 0
                    conn.sendall(f":{allowed}\r\n".encode("ascii"))
                else:
                    conn.sendall(b"-ERR unsupported\r\n")
                sf.close()
        srv.close()

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return port, stop_event, t


def test_redis_rate_limiter_honest_fallback_and_strict_mode():
    # 1. Without Redis URL -> honest fallback reporting
    with _new_client() as client:
        st = rate_limiter.status(probe=False)
        assert st["distributed"] is False
        assert st["backend"] == "in_memory_fallback"
        assert st["warning"]
        health = client.get("/api/v1/health").json()
        assert health["rate_limiting"]["distributed"] is False
        assert health["rate_limiting"]["backend"] == "in_memory_fallback"

    # 2. Strict mode with unreachable Redis -> fails closed (503)
    os.environ["ZENO_REDIS_URL"] = "redis://127.0.0.1:1/0"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
    get_settings.cache_clear()
    limiter_strict = DistributedRateLimiter()
    with pytest.raises(Exception) as exc:
        limiter_strict.check("strict_key", 5, 60)
    assert getattr(exc.value, "status_code", None) == 503

    # 3. Live loopback RESP2 Redis server -> distributed: True and enforces 429
    port, stop_event, thread = _start_mock_resp_server(limit_per_key=2)
    try:
        os.environ["ZENO_REDIS_URL"] = f"redis://127.0.0.1:{port}/0"
        os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "true"
        get_settings.cache_clear()
        limiter_redis = DistributedRateLimiter()
        limiter_redis.check("demo_user", 2, 60)
        limiter_redis.check("demo_user", 2, 60)
        with pytest.raises(Exception) as exc429:
            limiter_redis.check("demo_user", 2, 60)
        assert getattr(exc429.value, "status_code", None) == 429
        st_ok = limiter_redis.status(probe=True)
        assert st_ok["distributed"] is True
        assert st_ok["backend"] == "redis"
        assert st_ok["redis_reachable"] is True
        assert st_ok["warning"] is None
    finally:
        stop_event.set()
        thread.join(timeout=2)


def test_password_reset_enumeration_safe_expiry_single_use_and_session_revoke():
    captured_urls: list[str] = []

    def _fake_send(recipient_email: str, reset_url: str, expire_minutes: int) -> dict:
        captured_urls.append(reset_url)
        return {"sent": True, "configured": True, "reason": "delivered_mock"}

    with _new_client() as client:
        # Register & retain active refresh token
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "reset.u1@zeno.test", "password": "OldPassword123!", "full_name": "Reset User", "accept_terms": True},
        ).json()
        old_refresh = reg["refresh_token"]
        client.cookies.clear()

        with patch("app.api.v1.auth.send_password_reset_email", side_effect=_fake_send):
            r_missing = client.post("/api/v1/auth/forgot-password", json={"email": "doesnotexist@zeno.test"})
            r_exists = client.post("/api/v1/auth/forgot-password", json={"email": "reset.u1@zeno.test"})
        # Identical generic response prevents account enumeration
        assert r_missing.status_code == 200 and r_exists.status_code == 200
        assert r_missing.json() == r_exists.json()
        assert len(captured_urls) == 1

        raw_token = captured_urls[0].split("token=")[-1]
        # Only SHA-256 hash stored in DB (never raw token)
        with SessionLocal() as db:
            user = db.query(User).filter_by(email="reset.u1@zeno.test").first()
            rec = db.query(PasswordResetToken).filter_by(user_id=user.id).first()
            assert rec is not None
            assert rec.token_hash != raw_token
            assert rec.token_hash == hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            # Force expiry check first
            rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()

        exp_resp = client.post("/api/v1/auth/reset-password", json={"token": raw_token, "new_password": "NewPassword456!"})
        assert exp_resp.status_code == 400
        assert "expired" in exp_resp.json()["detail"].lower()

        # Issue a fresh reset token and use it successfully
        with patch("app.api.v1.auth.send_password_reset_email", side_effect=_fake_send):
            client.post("/api/v1/auth/forgot-password", json={"email": "reset.u1@zeno.test"})
        fresh_token = captured_urls[-1].split("token=")[-1]

        ok_reset = client.post("/api/v1/auth/reset-password", json={"token": fresh_token, "new_password": "NewPassword456!"})
        assert ok_reset.status_code == 200

        # Single-use: reusing the reset token must fail!
        reuse_reset = client.post("/api/v1/auth/reset-password", json={"token": fresh_token, "new_password": "AnotherPassword789!"})
        assert reuse_reset.status_code == 400

        # Existing refresh token was revoked during password reset
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401

        # Old password rejected, new password succeeds
        assert client.post("/api/v1/auth/login", json={"email": "reset.u1@zeno.test", "password": "OldPassword123!"}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "reset.u1@zeno.test", "password": "NewPassword456!"}).status_code == 200


def test_cookie_unauth_and_cross_user_isolation():
    with _new_client() as unauth:
        assert unauth.get("/api/v1/auth/me").status_code == 401
        assert unauth.get("/api/v1/mentor/conversations").status_code == 401

    with _new_client() as c_a, _new_client() as c_b:
        ra = _register_web(c_a, "iso.a@zeno.test", name="Alice")
        rb = _register_web(c_b, "iso.b@zeno.test", name="Bob")
        csrf_a = ra.cookies.get("zeno_csrf_token") or ra.json()["csrf_token"]
        csrf_b = rb.cookies.get("zeno_csrf_token") or rb.json()["csrf_token"]

        conv_a = c_a.post(
            "/api/v1/mentor/conversations",
            headers={"X-CSRF-Token": csrf_a},
            json={"title": "Alice Secret"},
        )
        assert conv_a.status_code == 201
        conv_id = conv_a.json()["id"]

        # Bob cannot read or delete Alice's conversation via cookie auth
        assert c_b.get(f"/api/v1/mentor/conversations/{conv_id}").status_code == 404
        assert c_b.delete(f"/api/v1/mentor/conversations/{conv_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404

        # Bob cannot read Alice's academic records
        alice_id = ra.json()["user"]["id"]
        assert c_b.get(f"/api/v1/academics/students/{alice_id}/records").status_code == 403


def test_concurrent_refresh_single_flight_and_subsequent_reuse_rejected():
    import time as _time
    from concurrent.futures import ThreadPoolExecutor

    import app.api.v1.auth as auth_mod
    from app.models.core_models import AuditLog

    with _new_client() as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "race.u1@zeno.test",
                "password": "StrongPhase2Password123!",
                "full_name": "Race User",
                "accept_terms": True,
            },
        ).json()
        rt1 = reg["refresh_token"]
        user_id = reg["user"]["id"]

    orig_create = auth_mod.create_access_token
    barrier = threading.Barrier(4, timeout=5)

    def _delayed_create(*args, **kwargs):
        # Hold the leader inside rotation briefly so all 3 follower threads deterministically overlap.
        _time.sleep(0.15)
        return orig_create(*args, **kwargs)

    def _do_refresh(_i: int):
        with _new_client() as c:
            barrier.wait()
            return c.post("/api/v1/auth/refresh", json={"refresh_token": rt1})

    with patch.object(auth_mod, "create_access_token", side_effect=_delayed_create):
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(_do_refresh, range(4)))

    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    returned_rts = {r.json()["refresh_token"] for r in responses}
    assert len(returned_rts) == 1, "All concurrent callers must coalesce onto one rotated refresh token"
    rt2 = next(iter(returned_rts))
    assert rt2 != rt1

    with SessionLocal() as db:
        rows = db.query(RefreshToken).filter_by(user_id=user_id).all()
        assert len(rows) == 2  # rt1 (rotated) + rt2 (active); NO duplicate issuance
        old_row = next(row for row in rows if row.token_hash == hash_token(rt1))
        new_row = next(row for row in rows if row.token_hash == hash_token(rt2))
        assert old_row.revoked_at is not None and old_row.revoked_reason == "rotated"
        assert new_row.revoked_at is None
        reuse_logs = (
            db.query(AuditLog)
            .filter_by(actor_id=user_id, action="auth.refresh_reuse")
            .all()
        )
        assert len(reuse_logs) == 0

    # Sequential replay of rt1 AFTER flight completes MUST trigger reuse detection & kill rt2
    with _new_client() as c:
        replay = c.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
        assert replay.status_code == 401
        assert "reuse" in replay.json()["detail"].lower()
        assert c.post("/api/v1/auth/refresh", json={"refresh_token": rt2}).status_code == 401

    # Logged-out revoked token stays rejected under concurrent replay
    with _new_client() as c:
        s = c.post(
            "/api/v1/auth/login",
            json={"email": "race.u1@zeno.test", "password": "StrongPhase2Password123!"},
        ).json()
        rt_out = s["refresh_token"]
        c.cookies.clear()
        assert c.post("/api/v1/auth/logout", json={"refresh_token": rt_out}).status_code == 200

    barrier2 = threading.Barrier(3, timeout=5)

    def _do_revoked(_i: int):
        with _new_client() as c:
            barrier2.wait()
            return c.post("/api/v1/auth/refresh", json={"refresh_token": rt_out})

    with ThreadPoolExecutor(max_workers=3) as pool:
        rev_resps = list(pool.map(_do_revoked, range(3)))
    assert all(r.status_code == 401 for r in rev_resps)


def _assert_cleared_cookies(headers: list[str], *, expect_secure: bool = False, expect_domain: str = ""):
    low = [h.lower() for h in headers]
    for name, path, httponly in (
        ("zeno_access_token", "/api", True),
        ("zeno_refresh_token", "/api/v1/auth", True),
        ("zeno_csrf_token", "/", False),
    ):
        matches = [h for h in low if h.startswith(f"{name}=")]
        assert matches, f"Missing Set-Cookie deletion header for {name} in {low}"
        hdr = matches[0]
        assert f"path={path}" in hdr
        assert "max-age=0" in hdr or '=""' in hdr
        assert "samesite=lax" in hdr
        if httponly:
            assert "httponly" in hdr
        else:
            assert "httponly" not in hdr
        if expect_secure:
            assert "secure" in hdr
        if expect_domain:
            assert f"domain={expect_domain.lower()}" in hdr


def test_cookie_clearing_on_logout_and_failed_refresh_with_matching_attributes():
    from app.core.security import clear_auth_cookies

    with _new_client() as client:
        r = _register_web(client, "clear.u1@zeno.test", name="Clear User")
        csrf = r.cookies.get("zeno_csrf_token") or r.json()["csrf_token"]

        # Successful logout clears all 3 cookies with matching attributes
        out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}, json={})
        assert out.status_code == 200
        _assert_cleared_cookies(out.headers.get_list("set-cookie"))

        # Failed refresh (missing token) actually sends Set-Cookie deletion headers (not swallowed!)
        miss = client.post("/api/v1/auth/refresh", json={})
        assert miss.status_code == 401
        _assert_cleared_cookies(miss.headers.get_list("set-cookie"))

        # Failed refresh (invalid token) sends Set-Cookie deletion headers
        inv = client.post("/api/v1/auth/refresh", json={"refresh_token": "totally-invalid-token-123456"})
        assert inv.status_code == 401
        _assert_cleared_cookies(inv.headers.get_list("set-cookie"))

        # Failed login (wrong password) also clears stale cookies
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"email": "clear.u1@zeno.test", "password": "WrongPassword999!"},
        )
        assert bad_login.status_code == 401
        _assert_cleared_cookies(bad_login.headers.get_list("set-cookie"))

        # Expired refresh token sends Set-Cookie deletion headers
        ok_login = client.post(
            "/api/v1/auth/login",
            json={"email": "clear.u1@zeno.test", "password": "StrongPhase2Password123!"},
        ).json()
        exp_rt = ok_login["refresh_token"]
        client.cookies.clear()
        with SessionLocal() as db:
            row = db.query(RefreshToken).filter_by(token_hash=hash_token(exp_rt)).first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        exp_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": exp_rt})
        assert exp_resp.status_code == 401
        _assert_cleared_cookies(exp_resp.headers.get_list("set-cookie"))

    # Production cookie clearing preserves Secure, HttpOnly, SameSite, Path, and Domain
    os.environ["ZENO_ENV"] = "production"
    os.environ["ZENO_COOKIE_SECURE"] = ""
    os.environ["ZENO_COOKIE_DOMAIN"] = ".zeno.example"
    get_settings.cache_clear()
    try:
        resp = Response()
        clear_auth_cookies(resp)
        _assert_cleared_cookies(resp.headers.getlist("set-cookie"), expect_secure=True, expect_domain=".zeno.example")
    finally:
        os.environ["ZENO_COOKIE_DOMAIN"] = ""


def test_docker_compose_redis_internal_config():
    compose_path = BACKEND_ROOT.parent / "docker-compose.yml"
    text = compose_path.read_text(encoding="utf-8")
    assert "redis://redis:6379/0" in text
    assert "ZENO_REDIS_URL:" in text
    assert "localhost:6379" not in text and "127.0.0.1:6379" not in text
    assert "redis-cli" in text
    assert 'ZENO_RATE_LIMIT_STRICT_REDIS: "true"' in text
    # Ensure Redis does not expose public ports
    redis_section = text.split("redis:\n", 1)[1].split("\n  backend:", 1)[0]
    assert "ports:" not in redis_section
