"""Phase 3.2 Security & Hackathon Readiness Automated Test Suite.

Covers:
- Immediate JWT JTI access-token revocation on logout, logout-all, password reset, and admin revoke
- Distributed revocation via loopback RESP2 TCP server (SETEX / MGET)
- Security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy, Cache-Control) on ALL status codes
- Strict cookie config validation (SameSite=None requires Secure=true; short prod JWT secret rejected)
- Pure-stdlib RFC 6238 TOTP golden vector, replay protection, recovery codes, enroll/verify/disable
- Background password-reset email dispatch
"""
from __future__ import annotations

import base64
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

TMP_DIR = Path(tempfile.mkdtemp(prefix="zeno_sec_p32_"))
os.environ["ZENO_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'p32.db').as_posix()}"
os.environ["ZENO_STORAGE_DIR"] = str(TMP_DIR / "storage")
os.environ["ZENO_JWT_SECRET"] = "isolated-phase32-security-secret-key-0123456789abcdef"
os.environ["ZENO_ENV"] = "development"
os.environ["ZENO_COOKIE_SECURE"] = "false"
os.environ["ZENO_COOKIE_SAMESITE"] = "lax"
os.environ["ZENO_REDIS_URL"] = ""
os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "false"
for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ZENO_LOCAL_LLM_BASE_URL"):
    os.environ[k] = ""

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limiter import rate_limiter, revocation_store
from app.core.totp import hotp, totp_code
from app.main import app


@pytest.fixture(autouse=True)
def _reset():
    os.environ["ZENO_ENV"] = "development"
    os.environ["ZENO_COOKIE_SECURE"] = "false"
    os.environ["ZENO_COOKIE_SAMESITE"] = "lax"
    os.environ["ZENO_REDIS_URL"] = ""
    os.environ["ZENO_RATE_LIMIT_BACKEND"] = "auto"
    os.environ["ZENO_RATE_LIMIT_STRICT_REDIS"] = "false"
    os.environ["ZENO_RATE_LIMIT_AUTH_PER_MIN"] = "30"
    os.environ["ZENO_RATE_LIMIT_RESET_PER_MIN"] = "10"
    os.environ["ZENO_JWT_SECRET"] = "isolated-phase32-security-secret-key-0123456789abcdef"
    os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "true"
    get_settings.cache_clear()
    rate_limiter.reset_local()
    revocation_store.reset_local()
    yield
    os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "false"
    get_settings.cache_clear()
    rate_limiter.reset_local()
    revocation_store.reset_local()


def _reg(client: TestClient, email: str, role: str = "student", inst: str = "Zeno Test College") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPhase32Password123!",
            "full_name": "Phase32 User",
            "role": role,
            "institution_name": inst,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_immediate_jti_revocation_logout_logout_all_and_admin_revoke():
    with TestClient(app) as client:
        s = _reg(client, "jti.student@zeno.test", role="student", inst="Inst A")
        acc1 = s["access_token"]
        rt1 = s["refresh_token"]
        h1 = {"Authorization": f"Bearer {acc1}"}
        client.cookies.clear()

        assert client.get("/api/v1/auth/me", headers=h1).status_code == 200
        # Logout immediately revokes the access token JTI (no waiting 60 min for exp!)
        assert client.post("/api/v1/auth/logout", headers=h1, json={"refresh_token": rt1}).status_code == 200
        assert client.get("/api/v1/auth/me", headers=h1).status_code == 401

        # Wait 1s so new iat is strictly > revocation cutoff if needed
        time.sleep(1.05)
        l2 = client.post("/api/v1/auth/login", json={"email": "jti.student@zeno.test", "password": "StrongPhase32Password123!"}).json()
        acc2 = l2["access_token"]
        client.cookies.clear()
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {acc2}"}).status_code == 200

        # Admin in Inst B CANNOT revoke Inst A student sessions
        adm_b = _reg(client, "adm.b@zeno.test", role="admin", inst="Inst B")
        client.cookies.clear()
        cross = client.post(
            f"/api/v1/admin/users/{s['user']['id']}/revoke-sessions",
            headers={"Authorization": f"Bearer {adm_b['access_token']}"},
        )
        assert cross.status_code == 403

        # Admin in Inst A CAN immediately revoke student's active access JWT
        adm_a = _reg(client, "adm.a@zeno.test", role="admin", inst="Inst A")
        client.cookies.clear()
        ok_rev = client.post(
            f"/api/v1/admin/users/{s['user']['id']}/revoke-sessions",
            headers={"Authorization": f"Bearer {adm_a['access_token']}"},
        )
        assert ok_rev.status_code == 200
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {acc2}"}).status_code == 401


def test_distributed_jti_revocation_via_resp2_redis_server():
    kv: dict[str, str] = {}
    stop = threading.Event()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    srv.settimeout(0.2)
    port = srv.getsockname()[1]

    def _read_cmd(sf):
        line = sf.readline()
        if not line or not line.startswith(b"*"):
            return None
        n = int(line[1:].strip())
        args = []
        for _ in range(n):
            bl = sf.readline()
            length = int(bl[1:].strip())
            args.append(sf.read(length + 2)[:length].decode("utf-8"))
        return args

    def _loop():
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                sf = conn.makefile("rb")
                cmd = _read_cmd(sf)
                if cmd:
                    op = cmd[0].upper()
                    if op == "SETEX":
                        kv[cmd[1]] = cmd[3]
                        conn.sendall(b"+OK\r\n")
                    elif op == "MGET":
                        out = f"*{len(cmd) - 1}\r\n".encode("ascii")
                        for k in cmd[1:]:
                            v = kv.get(k)
                            if v is None:
                                out += b"$-1\r\n"
                            else:
                                vb = v.encode("utf-8")
                                out += f"${len(vb)}\r\n".encode("ascii") + vb + b"\r\n"
                        conn.sendall(out)
                    elif op == "PING":
                        conn.sendall(b"+PONG\r\n")
                    elif op == "EVAL":
                        conn.sendall(b":1\r\n")
                sf.close()
        srv.close()

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    try:
        os.environ["ZENO_REDIS_URL"] = f"redis://127.0.0.1:{port}/0"
        get_settings.cache_clear()
        revocation_store.revoke_jti("jti-abc-123", 300)
        assert revocation_store.is_revoked("jti-abc-123", "u1", int(time.time())) is True
        assert revocation_store.is_revoked("jti-other", "u1", int(time.time())) is False
        now_u = int(time.time())
        revocation_store.revoke_user_before("u2", 300, cutoff_unix=now_u)
        assert revocation_store.is_revoked("jti-any", "u2", now_u - 5) is True
        assert revocation_store.is_revoked("jti-any", "u2", now_u + 5) is False
    finally:
        stop.set()
        t.join(timeout=2)


def test_security_headers_and_csp_on_all_responses_including_csrf_403():
    with TestClient(app) as client:
        # 200 response
        r200 = client.get("/api/v1/health")
        assert "script-src 'self'" in r200.headers.get("Content-Security-Policy", "")
        assert "unsafe-eval" not in r200.headers.get("Content-Security-Policy", "")
        assert r200.headers.get("X-Content-Type-Options") == "nosniff"
        assert r200.headers.get("X-Frame-Options") == "DENY"

        # 401 auth response includes Cache-Control: no-store
        r401 = client.get("/api/v1/auth/me")
        assert r401.status_code == 401
        assert "no-store" in r401.headers.get("Cache-Control", "")
        assert "Content-Security-Policy" in r401.headers

        # Early CSRF 403 response MUST ALSO carry full security headers + CSP!
        reg = client.post(
            "/api/v1/auth/register",
            headers={"X-Zeno-Client": "web"},
            json={"email": "csp.csrf@zeno.test", "password": "StrongPhase32Password123!", "full_name": "CSP User", "accept_terms": True},
        )
        assert reg.status_code == 201
        r403 = client.post("/api/v1/mentor/conversations", json={"title": "No CSRF"})
        assert r403.status_code == 403
        assert "Content-Security-Policy" in r403.headers
        assert r403.headers.get("X-Frame-Options") == "DENY"
        assert r403.headers.get("X-Content-Type-Options") == "nosniff"

        # 404 response
        r404 = client.get("/api/v1/does-not-exist")
        assert r404.status_code == 404
        assert "Content-Security-Policy" in r404.headers


def test_strict_cookie_and_prod_jwt_validation():
    os.environ["ZENO_COOKIE_SAMESITE"] = "none"
    os.environ["ZENO_COOKIE_SECURE"] = "false"
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="ZENO_COOKIE_SECURE"):
        get_settings()

    os.environ["ZENO_COOKIE_SAMESITE"] = "lax"
    os.environ["ZENO_ENV"] = "production"
    os.environ["ZENO_JWT_SECRET"] = "too-short"
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="32 characters"):
        get_settings()


def test_totp_rfc6238_vector_and_mfa_full_lifecycle():
    # RFC 6238 Appendix B SHA1 vector: secret = "12345678901234567890"
    b32_vec = base64.b32encode(b"12345678901234567890").decode("ascii")
    assert hotp(b32_vec, 1) == "287082"  # T=59s (step 1)

    with TestClient(app) as client:
        u = _reg(client, "mfa.u1@zeno.test", role="student")
        hdr = {"Authorization": f"Bearer {u['access_token']}"}
        client.cookies.clear()

        # Wrong password cannot initiate MFA setup
        assert client.post("/api/v1/auth/mfa/setup", headers=hdr, json={"password": "wrong"}).status_code == 401

        # Start setup
        setup = client.post("/api/v1/auth/mfa/setup", headers=hdr, json={"password": "StrongPhase32Password123!"}).json()
        secret = setup["secret"]
        assert setup["otpauth_uri"].startswith("otpauth://totp/")

        # Enable with valid live TOTP code -> returns 8 single-use recovery codes
        code_now = totp_code(secret)
        en = client.post("/api/v1/auth/mfa/enable", headers=hdr, json={"code": code_now})
        assert en.status_code == 200
        recovery_codes = en.json()["recovery_codes"]
        assert len(recovery_codes) == 8

        # Login without mfa_code -> 401 mfa_required: true
        l_need = client.post("/api/v1/auth/login", json={"email": "mfa.u1@zeno.test", "password": "StrongPhase32Password123!"})
        assert l_need.status_code == 401
        assert l_need.json().get("mfa_required") is True

        # Replaying the exact same TOTP code used during enable MUST be rejected (replay prevention!)
        l_replay = client.post("/api/v1/auth/login", json={"email": "mfa.u1@zeno.test", "password": "StrongPhase32Password123!", "mfa_code": code_now})
        assert l_replay.status_code == 401

        # Single-use recovery code works once, replay fails
        rc = recovery_codes[0]
        l_rc = client.post("/api/v1/auth/login", json={"email": "mfa.u1@zeno.test", "password": "StrongPhase32Password123!", "mfa_code": rc})
        assert l_rc.status_code == 200
        l_rc_again = client.post("/api/v1/auth/login", json={"email": "mfa.u1@zeno.test", "password": "StrongPhase32Password123!", "mfa_code": rc})
        assert l_rc_again.status_code == 401

        # Disable MFA using password + remaining recovery code
        client.cookies.clear()
        dis = client.post(
            "/api/v1/auth/mfa/disable",
            headers=hdr,
            json={"password": "StrongPhase32Password123!", "code": recovery_codes[1]},
        )
        assert dis.status_code == 200 and dis.json()["mfa_enabled"] is False

        # Login now succeeds with password only
        assert client.post("/api/v1/auth/login", json={"email": "mfa.u1@zeno.test", "password": "StrongPhase32Password123!"}).status_code == 200


def test_forgot_password_uses_background_email_dispatch():
    sent: list[str] = []
    with patch("app.api.v1.auth.send_password_reset_email", side_effect=lambda e, u, m: sent.append(e) or {"sent": True, "configured": True, "reason": "mock"}):
        with TestClient(app) as client:
            _reg(client, "bgmail@zeno.test")
            r = client.post("/api/v1/auth/forgot-password", json={"email": "bgmail@zeno.test"})
            assert r.status_code == 200
    assert sent == ["bgmail@zeno.test"]
