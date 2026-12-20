# Future Scope

1. **Staging & Cloud Infrastructure Rollout:** Bring up `docker-compose.yml` with real `pgvector/pgvector:pg16`, `redis:7-alpine`, HTTPS/TLS termination, automated backups, and transactional SMTP (SES / Postmark / Resend).
2. **React Router v7 Upgrade:** Perform a tested migration from `react-router-dom@6.30.6` to `v7.18.8+` to clear current `npm audit` advisories.
3. **KMS Envelope Encryption & Pooled Redis Client:** Encrypt `users.mfa_secret` at rest and adopt pooled `redis.asyncio` connections for high-throughput deployments.
4. **Automated Playwright E2E Suite & CI/CD:** Run cross-browser visual E2E tests, `pip-audit`, `npm audit`, and secret scanning on every pull request.
5. **Institutional Integrations:** SAML/OIDC SSO, LMS sync, attendance modules, multi-campus analytics, and ClamAV document scanning.
6. **Calendar & Notification Channels:** Two-way Google Calendar / Outlook OAuth sync, web push notifications, and scheduled email deadline digests.
7. **Semantic RAG & Multilingual Expansion:** Activate `pgvector` embeddings over uploaded academic PDFs and regional-language voice/study support across more global education boards.
