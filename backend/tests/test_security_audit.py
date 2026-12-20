"""Isolated Production Security Audit Test Suite for Project ZENO.

Runs strictly against a temporary SQLite database and temp storage directory.
Never touches backend/zeno.db or exposes real API keys/secrets.
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
from pathlib import Path

TMP_DIR = Path(tempfile.mkdtemp(prefix="zeno_sec_test_"))
os.environ["ZENO_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'sec_test.db').as_posix()}"
os.environ["ZENO_STORAGE_DIR"] = str(TMP_DIR / "storage")
os.environ["ZENO_JWT_SECRET"] = "isolated-security-audit-secret-key-0123456789abcdef"
os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "false"
for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ZENO_LOCAL_LLM_BASE_URL"):
    os.environ[k] = ""

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi.testclient import TestClient

from app.core.security import rate_limiter
from app.main import app
from app.models.ecosystem_models import NewsSource
from app.services.llm_gateway import redact_secrets
from app.services.news_service import _parse_feed_xml


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    os.environ["ZENO_ALLOW_ADMIN_SELF_REGISTER"] = "false"
    from app.core.config import get_settings
    get_settings.cache_clear()
    rate_limiter._buckets.clear()
    yield
    rate_limiter._buckets.clear()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _reg(client: TestClient, email: str, role: str = "student", name: str = "Sec User", inst: str = "Sec College") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongAuditPassword123!",
            "full_name": name,
            "role": role,
            "country": "India",
            "age": 21,
            "institution_name": inst,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_security_headers_and_no_secret_exposure(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert r.headers.get("X-XSS-Protection") == "0"
    assert "camera=(self)" in r.headers.get("Permissions-Policy", "")
    body = r.text.lower()
    assert "api_key" not in body and "jwt_secret" not in body and "password" not in body

    ms = client.get("/api/v1/mentor/status")
    assert ms.status_code == 200
    assert "password" not in ms.text.lower()


def test_unauthenticated_and_tampered_jwt_rejected(client: TestClient):
    for ep in (
        "/api/v1/auth/me",
        "/api/v1/mentor/conversations",
        "/api/v1/network/posts/fake-post-id/comments",
        "/api/v1/exams/available",
        "/api/v1/opportunities/my/tracked",
        "/api/v1/admin/overview",
    ):
        assert client.get(ep).status_code == 401, f"Expected 401 for {ep}"

    # alg=none forged JWT must be rejected
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pld = base64.urlsafe_b64encode(json.dumps({"sub": "fake", "role": "admin", "iss": "zeno-api", "exp": 9999999999}).encode()).rstrip(b"=").decode()
    forged = f"{hdr}.{pld}."
    assert client.get("/api/v1/auth/me", headers=_hdr(forged)).status_code == 401


def test_admin_self_registration_blocked(client: TestClient):
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker.admin@zeno.test",
            "password": "StrongAuditPassword123!",
            "full_name": "Evil Admin",
            "role": "admin",
            "accept_terms": True,
        },
    )
    assert r.status_code == 403


def test_rbac_cross_role_and_cross_user_isolation(client: TestClient):
    s1 = _reg(client, "sec.s1@zeno.test", role="student", name="Alice")
    s2 = _reg(client, "sec.s2@zeno.test", role="student", name="Bob")
    t1 = _reg(client, "sec.t1@zeno.test", role="teacher", name="Prof Sec")
    h1, h2, ht = _hdr(s1["access_token"]), _hdr(s2["access_token"]), _hdr(t1["access_token"])

    # Student blocked from teacher/admin endpoints
    assert client.post("/api/v1/teacher/classrooms", headers=h1, json={"name": "Hack", "subject": "X"}).status_code == 403
    assert client.get("/api/v1/admin/overview", headers=h1).status_code == 403
    assert client.get("/api/v1/exams/question-bank", headers=h1).status_code == 403
    assert client.post("/api/v1/opportunities", headers=h1, json={"title": "Bad", "organization": "X", "opportunity_type": "hackathon", "official_url": "https://example.edu/x"}).status_code == 403
    assert client.get("/api/v1/admin/overview", headers=ht).status_code == 403

    # Cross-student private conversation isolation
    conv = client.post("/api/v1/mentor/conversations", headers=h1, json={"title": "Private"}).json()
    assert client.get(f"/api/v1/mentor/conversations/{conv['id']}", headers=h2).status_code == 404
    assert client.delete(f"/api/v1/mentor/conversations/{conv['id']}", headers=h2).status_code == 404

    # Cross-student academic records isolation
    assert client.get(f"/api/v1/academics/students/{s1['user']['id']}/records", headers=h2).status_code == 403


def test_connection_self_accept_and_private_community_blocked(client: TestClient):
    u1 = _reg(client, "net.u1@zeno.test", role="student", name="Net One")
    u2 = _reg(client, "net.u2@zeno.test", role="student", name="Net Two")
    h1, h2 = _hdr(u1["access_token"]), _hdr(u2["access_token"])

    # u1 requests u2 -> u1 MUST NOT self-accept!
    req = client.post("/api/v1/network/connections/request", headers=h1, json={"addressee_id": u2["user"]["id"]}).json()
    assert client.patch(f"/api/v1/network/connections/{req['id']}", headers=h1, json={"status": "accepted"}).status_code == 403

    # Viewing messages without accepted connection must return 403
    assert client.get(f"/api/v1/network/messages/{u2['user']['id']}", headers=h1).status_code == 403

    # u2 blocks u1 -> neither can accept/delete block or message
    assert client.patch(f"/api/v1/network/connections/{req['id']}", headers=h2, json={"status": "blocked"}).status_code == 200
    assert client.delete(f"/api/v1/network/connections/{req['id']}", headers=h1).status_code == 403
    assert client.patch(f"/api/v1/network/connections/{req['id']}", headers=h1, json={"status": "accepted"}).status_code == 403

    # Private community protection
    comm = client.post(
        "/api/v1/network/communities",
        headers=h1,
        json={"name": "Secret Research Group", "category": "research", "description": "Members only group", "is_private": True},
    ).json()
    post = client.post(
        f"/api/v1/network/communities/{comm['id']}/posts",
        headers=h1,
        json={"title": "Confidential Draft", "body": "Only members may read this."},
    ).json()
    assert client.get(f"/api/v1/network/communities/{comm['id']}/posts", headers=h2).status_code == 403
    assert client.post(f"/api/v1/network/communities/{comm['id']}/posts", headers=h2, json={"title": "Intrude", "body": "Nope!"}).status_code == 403
    assert client.get(f"/api/v1/network/posts/{post['id']}/comments", headers=h2).status_code == 403
    assert client.post(f"/api/v1/network/posts/{post['id']}/comments", headers=h2, json={"body": "Nope"}).status_code == 403


def test_sqli_xss_csv_xml_and_upload_guards(client: TestClient):
    s = _reg(client, "sqli.stud@zeno.test", role="student", name="=CMD|' /C calc'!A0")
    t = _reg(client, "sqli.teach@zeno.test", role="teacher", name="Safe Teacher")
    hs, ht = _hdr(s["access_token"]), _hdr(t["access_token"])

    # SQL injection payload in search endpoints -> safe empty/filtered response, never 500
    sqli = "' OR 1=1 --"
    assert client.get("/api/v1/network/directory", params={"q": sqli}, headers=hs).status_code == 200
    assert client.get("/api/v1/opportunities", params={"q": sqli}, headers=hs).status_code == 200
    assert client.get("/api/v1/intel/news", params={"q": sqli}).status_code == 200

    # Dangerous executable upload rejected
    bad_up = client.post(
        "/api/v1/academics/documents/upload",
        headers=hs,
        data={"doc_type": "marksheet"},
        files={"file": ("malware.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert bad_up.status_code == 400

    # XML entity expansion rejected
    xxe_xml = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel></channel></rss>'
    with pytest.raises(ValueError, match="DTD/ENTITY"):
        _parse_feed_xml(xxe_xml, NewsSource(name="Evil", feed_url="https://evil.example/rss", category="general"))

    # CSV formula injection neutralized & exam evaluation bounds enforced
    cls = client.post("/api/v1/teacher/classrooms", headers=ht, json={"name": "CSV Guard", "subject": "Sec"}).json()
    client.post("/api/v1/teacher/classrooms/join", headers=hs, json={"invite_code": cls["invite_code"]})
    ex = client.post(
        "/api/v1/exams",
        headers=ht,
        json={
            "classroom_id": cls["id"],
            "title": "Sec Exam",
            "subject": "Sec",
            "duration_minutes": 15,
            "inline_questions": [{"prompt": "Explain XSS mitigation.", "question_type": "short_answer", "marks": 10}],
        },
    ).json()
    sess = client.post(f"/api/v1/exams/{ex['id']}/start", headers=hs, json={"acknowledged_integrity": True}).json()
    aid = sess["attempt_id"]
    qid = sess["questions"][0]["id"]
    # Student cannot self-evaluate!
    assert client.post(f"/api/v1/exams/attempts/{aid}/evaluate", headers=hs, json={"manual_scores": {qid: 10}}).status_code == 403
    # Teacher cannot assign score > max marks or negative!
    assert client.post(f"/api/v1/exams/attempts/{aid}/evaluate", headers=ht, json={"manual_scores": {qid: 99}}).status_code == 400
    assert client.post(f"/api/v1/exams/attempts/{aid}/evaluate", headers=ht, json={"manual_scores": {qid: -1}}).status_code == 400
    # Submit & reject post-submit violation injection
    assert client.post(f"/api/v1/exams/attempts/{aid}/submit", headers=hs).status_code == 200
    assert client.post(f"/api/v1/exams/attempts/{aid}/integrity", headers=hs, json={"event_type": "tab_hidden"}).status_code == 409

    csv_resp = client.get(f"/api/v1/exams/{ex['id']}/report.csv", headers=ht)
    assert csv_resp.status_code == 200
    assert "'=CMD" in csv_resp.text  # Leading single-quote neutralizes formula execution

    # Secret redaction helper check
    fake_key = "AIzaSyFAKEKEYFORUNITTESTONLY123456"
    os.environ["GEMINI_API_KEY"] = fake_key
    from app.core.config import get_settings
    get_settings.cache_clear()
    assert fake_key not in redact_secrets(f"Failed calling URL with {fake_key}")
    os.environ["GEMINI_API_KEY"] = ""
    get_settings.cache_clear()


def test_rate_limiter_enforces_429(client: TestClient):
    from app.core.config import get_settings

    limit = get_settings().rate_limit_auth_per_min
    statuses = []
    for _ in range(limit + 2):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@zeno.test", "password": "WrongPassword123!"},
        )
        statuses.append(r.status_code)
    assert 401 in statuses
    assert 429 in statuses
