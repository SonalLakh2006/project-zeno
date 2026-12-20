"""Configurable SMTP email delivery service for transactional security emails.

STRICT SECURITY RULES:
- Credentials are read strictly from environment variables via get_settings().
- Never hardcodes, returns, or logs SMTP passwords or raw reset tokens.
- Reports honest delivery status internally without leaking account existence externally.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import time
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger("zeno.email")


def smtp_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def send_password_reset_email(recipient_email: str, reset_url: str, expire_minutes: int) -> dict:
    """Send password reset email via configured SMTP server.

    Returns {"sent": bool, "configured": bool, "reason": str}.
    Never raises secrets or logs raw tokens.
    """
    s = get_settings()
    if not smtp_configured():
        logger.warning(
            "Password reset email skipped: SMTP is not configured (set ZENO_SMTP_HOST and ZENO_SMTP_FROM)."
        )
        return {"sent": False, "configured": False, "reason": "smtp_not_configured"}

    msg = EmailMessage()
    msg["Subject"] = f"{s.app_name} — Password Reset Request"
    msg["From"] = s.smtp_from
    msg["To"] = recipient_email
    msg.set_content(
        f"You requested a password reset for your {s.app_name} account.\n\n"
        f"Use the single-use link below within {expire_minutes} minutes:\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email — your password will remain unchanged.\n"
    )

    last_exc = "unknown"
    for attempt in range(1, 3):
        try:
            if s.smtp_port == 465:
                ctx = ssl.create_default_context()
                with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=10, context=ctx) as server:
                    if s.smtp_username and s.smtp_password:
                        server.login(s.smtp_username, s.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as server:
                    if s.smtp_use_tls:
                        server.starttls(context=ssl.create_default_context())
                    if s.smtp_username and s.smtp_password:
                        server.login(s.smtp_username, s.smtp_password)
                    server.send_message(msg)
            return {"sent": True, "configured": True, "reason": "delivered"}
        except Exception as exc:
            last_exc = type(exc).__name__
            if attempt < 2:
                time.sleep(0.3)
    logger.error("SMTP delivery failed after retry (%s).", last_exc)
    return {"sent": False, "configured": True, "reason": f"smtp_error:{last_exc}"}
