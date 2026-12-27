"""בניית תוכן התראות מייל RTL בעברית למשרד (מוכן לשליחה דרך Make או SMTP ישיר) עם escape מלא נגד HTML injection."""

from __future__ import annotations

import html
import smtplib
from datetime import datetime, timedelta, timezone
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr, parseaddr
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import AgentSettings

try:
    IL_TZ = ZoneInfo("Asia/Jerusalem")
except ZoneInfoNotFoundError:
    IL_TZ = timezone(timedelta(hours=2))


def _format_from_header(raw_from: str) -> str:
    """מקודד שם תצוגה בעברית לפי RFC 2047 תוך השארת כתובת המייל נקייה ל-Gmail/SMTP."""
    name, addr = parseaddr(raw_from or "")
    if not addr:
        return raw_from
    if not name:
        return addr
    return formataddr((str(Header(name, "utf-8")), addr))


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


def build_office_alert_text(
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
    lines = [
        f"[{badge}] {title}",
        f"לקוח: {customer_name or 'לא מזוהה'}",
        f"מספר לקוח: {customer_number or '—'}",
        f"טלפון: {phone}",
        f"מועד פנייה: {now_il}",
    ]
    for k, v in extra_rows or []:
        lines.append(f"{k}: {v}")
    lines.append("")
    lines.append("תוכן ההודעה:")
    lines.append(details)
    return "\n".join(lines)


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
        body_text = build_office_alert_text(
            badge=badge,
            title=title,
            customer_name=customer_name,
            customer_number=customer_number,
            phone=phone,
            details=details,
            extra_rows=extra_rows,
        )
        base_payload: dict[str, Any] = {
            "to": self.s.office_alert_email,
            "subject": subject,
            "html": body_html,
            "text": body_text,
            "badge": badge,
            "title": title,
            "customerName": customer_name or "לא מזוהה",
            "customerNumber": customer_number or "",
            "phone": phone,
            "details": details,
        }

        if dry_run or not self.s.smtp_configured:
            return {
                **base_payload,
                "executed": False,
                "sentByServer": False,
                "dryRun": bool(dry_run),
                "reason": "dry_run" if dry_run else "delegate_to_make",
            }

        msg = MIMEText(body_html, "html", "utf-8")
        msg["Subject"] = str(Header(subject, "utf-8"))
        msg["From"] = _format_from_header(self.s.smtp_from)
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
            return {**base_payload, "executed": True, "sentByServer": True, "dryRun": False}
        except Exception as e:
            return {
                **base_payload,
                "executed": False,
                "sentByServer": False,
                "dryRun": False,
                "reason": f"smtp_error_{type(e).__name__}",
            }
