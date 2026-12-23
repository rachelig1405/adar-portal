"""שליחת התראות מייל RTL בעברית למשרד (office@adar26.co.il) עם escape מלא נגד HTML injection."""

from __future__ import annotations

import html
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import AgentSettings

try:
    IL_TZ = ZoneInfo("Asia/Jerusalem")
except ZoneInfoNotFoundError:
    IL_TZ = timezone(timedelta(hours=2))


def build_office_alert_html(
    *,
    badge: str,
    title: str,
    customer_name: str | None,
    customer_number: str | None,
    phone: str,
    details: str,
    extra_rows: list[tuple[str, str]] | None = None,
) -> str:
    now_il = datetime.now(IL_TZ).strftime("%d/%m/%Y %H:%M:%S")
    rows_html = "".join(
        f'<tr><td style="padding:6px 10px;border:1px solid #e2e8f0;background:#f8fafc;font-weight:700">'
        f"{html.escape(k)}</td>"
        f'<td style="padding:6px 10px;border:1px solid #e2e8f0">{html.escape(v)}</td></tr>'
        for k, v in (extra_rows or [])
    )
    return (
        '<div dir="rtl" style="font-family:Arial,sans-serif;max-width:580px;margin:0 auto;'
        'padding:20px;border:1px solid #e2e8f0;border-radius:12px;background:#fff;color:#0f172a">'
        f'<div style="display:inline-block;padding:3px 10px;border-radius:999px;background:#e8f1fc;'
        f'color:#124e8a;font-size:12px;font-weight:700;margin-bottom:10px">{html.escape(badge)}</div>'
        f'<h2 style="margin:0 0 12px;font-size:18px;color:#0f2942">{html.escape(title)}</h2>'
        '<table style="width:100%;border-collapse:collapse;font-size:13.5px;margin-bottom:14px">'
        f'<tr><td style="padding:6px 10px;border:1px solid #e2e8f0;background:#f8fafc;font-weight:700;width:32%">לקוח</td>'
        f'<td style="padding:6px 10px;border:1px solid #e2e8f0">{html.escape(customer_name or "לא מזוהה")}</td></tr>'
        f'<tr><td style="padding:6px 10px;border:1px solid #e2e8f0;background:#f8fafc;font-weight:700">מספר לקוח</td>'
        f'<td style="padding:6px 10px;border:1px solid #e2e8f0" dir="ltr">{html.escape(customer_number or "—")}</td></tr>'
        f'<tr><td style="padding:6px 10px;border:1px solid #e2e8f0;background:#f8fafc;font-weight:700">טלפון</td>'
        f'<td style="padding:6px 10px;border:1px solid #e2e8f0" dir="ltr">{html.escape(phone)}</td></tr>'
        f'<tr><td style="padding:6px 10px;border:1px solid #e2e8f0;background:#f8fafc;font-weight:700">מועד פנייה</td>'
        f'<td style="padding:6px 10px;border:1px solid #e2e8f0">{html.escape(now_il)}</td></tr>'
        f"{rows_html}</table>"
        f'<div style="padding:12px 14px;border-radius:8px;background:#f8fafc;'
        f'border-right:4px solid #0f2942;font-size:14px;white-space:pre-wrap">{html.escape(details)}</div>'
        '<p style="margin:14px 0 0;font-size:11.5px;color:#64748b">'
        "התראה אוטומטית מסוכן הוואטסאפ של פורטל העובדים — לא בוצע שום שינוי אוטומטי בנתונים."
        "</p></div>"
    )


class OfficeEmailAlerter:
    def __init__(self, settings: AgentSettings) -> None:
        self.s = settings

    def send_alert(
        self,
        *,
        subject: str,
        badge: str,
        title: str,
        customer_name: str | None,
        customer_number: str | None,
        phone: str,
        details: str,
        extra_rows: list[tuple[str, str]] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        body_html = build_office_alert_html(
            badge=badge,
            title=title,
            customer_name=customer_name,
            customer_number=customer_number,
            phone=phone,
            details=details,
            extra_rows=extra_rows,
        )
        if dry_run or not self.s.smtp_configured:
            return {
                "executed": False,
                "to": self.s.office_alert_email,
                "subject": subject,
                "reason": "dry_run" if dry_run else "smtp_unconfigured",
            }

        msg = MIMEText(body_html, "html", "utf-8")
        msg["Subject"] = subject
        msg["From"] = self.s.smtp_from
        msg["To"] = self.s.office_alert_email

        try:
            if self.s.smtp_port == 465:
                with smtplib.SMTP_SSL(self.s.smtp_host, self.s.smtp_port, timeout=15) as srv:
                    if self.s.smtp_user:
                        srv.login(self.s.smtp_user, self.s.smtp_pass)
                    srv.send_message(msg)
            else:
                with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15) as srv:
                    srv.starttls()
                    if self.s.smtp_user:
                        srv.login(self.s.smtp_user, self.s.smtp_pass)
                    srv.send_message(msg)
            return {"executed": True, "to": self.s.office_alert_email, "subject": subject}
        except Exception as e:
            return {
                "executed": False,
                "to": self.s.office_alert_email,
                "subject": subject,
                "reason": f"smtp_error_{type(e).__name__}",
            }
