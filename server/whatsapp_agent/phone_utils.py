"""כלי נורמליזציית טלפון ישראלי, רשימת התעלמות, תאריכים (Asia/Jerusalem) וסיווג כוונות."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import DEFAULT_IGNORED_PHONES, FORBIDDEN_OUTPUT_MARKERS

try:
    IL_TZ = ZoneInfo("Asia/Jerusalem")
except ZoneInfoNotFoundError:
    # גיבוי לסביבות ללא חבילת tzdata (למשל Windows); בייצור מומלץ להתקין tzdata.
    IL_TZ = timezone(timedelta(hours=2))


@dataclass(frozen=True)
class NormalizedPhone:
    digits: str
    canonical: str  # 972507356590
    local: str      # 0507356590
    tail9: str      # 507356590
    valid: bool


def normalize_israeli_phone(raw: str | None) -> NormalizedPhone:
    digits = re.sub(r"\D", "", str(raw or ""))
    if not digits:
        return NormalizedPhone("", "", "", "", False)

    body = digits
    if body.startswith("00972"):
        body = body[5:]
    elif body.startswith("972"):
        body = body[3:]
    elif body.startswith("0"):
        body = body[1:]

    if body.startswith("0"):
        body = body[1:]

    valid = 8 <= len(body) <= 10
    tail9 = body[-9:] if len(body) >= 9 else body
    canonical = f"972{body}" if valid else digits
    local = f"0{body}" if valid else digits
    return NormalizedPhone(digits, canonical, local, tail9, valid)


def phones_match(a: str | None, b: str | None) -> bool:
    na = normalize_israeli_phone(a)
    nb = normalize_israeli_phone(b)
    return na.valid and nb.valid and na.canonical == nb.canonical


def is_ignored_phone(
    phone: str | None, extra_ignored: tuple[str, ...] = ()
) -> bool:
    n = normalize_israeli_phone(phone)
    if not n.canonical:
        return False
    blocked = {
        normalize_israeli_phone(p).canonical
        for p in (*DEFAULT_IGNORED_PHONES, *extra_ignored)
        if normalize_israeli_phone(p).canonical
    }
    return n.canonical in blocked


def today_israel_iso(now: datetime | None = None) -> str:
    dt = now.astimezone(IL_TZ) if now else datetime.now(IL_TZ)
    return dt.strftime("%Y-%m-%d")


def tomorrow_israel_iso(now: datetime | None = None) -> str:
    dt = (now.astimezone(IL_TZ) if now else datetime.now(IL_TZ)) + timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


def format_iso_date_he(iso: str | None) -> str:
    clean = str(iso or "").strip()[:10]
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", clean)
    if not m:
        return clean or "לא צוין"
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"


def is_past_delivery_date(
    delivery_date: str | None, today_iso: str | None = None
) -> bool:
    """מחזיר True רק אם להזמנה יש תאריך אספקה תקין שכבר עבר (קטן מהיום בשעון ישראל)."""
    clean = str(delivery_date or "").strip()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", clean):
        return False
    today = today_iso or today_israel_iso()
    return clean < today


def is_pure_thanks(text: str | None) -> bool:
    """מזהה הודעת תודה/פרידה קצרה בלבד (כגון 'תודה רבה', 'מעולה תודה', 'יום טוב') ללא שאלה או אישור."""
    t = (text or "").strip().lower()
    cleaned = re.sub(r"[\s!?.,:;\"'״׳\-–—❤️🙏👍👌😊🙂]+", " ", t).strip()
    if not cleaned:
        return False
    return bool(
        re.fullmatch(
            r"(תודה|תודה רבה|תודה רבה רבה|תודה מראש|תודה מיה|אחלה תודה|מעולה תודה|סבבה תודה|בסדר תודה|מצוין תודה|יופי תודה|תודה לכן|תודה לכם|יום טוב|יום נעים|שבת שלום|סופש נעים|סוף שבוע נעים|thanks|thank you|thx)",
            cleaned,
        )
    )



def classify_intent(
    text: str,
    *,
    message_type: str = "text",
    is_delivery_note_template_reply: bool = False,
) -> str:
    """סיווג כוונת לקוח דטרמיניסטי בעברית (אפס תלות במודל AI להחלטות קריטיות)."""
    if message_type in {"button", "interactive"}:
        return "template_button_passthrough"
    if is_delivery_note_template_reply:
        return "delivery_note_reply"

    t = (text or "").strip().lower()
    # ברכה בלבד ללא שאלה/בקשה (למשל "היי", "שלום", "בוקר טוב", "היי מיה")
    cleaned_greeting = re.sub(r"[\s!?.,:;\"'״׳\-–—❤️🙏👋😊🙂]+", " ", t).strip()
    if cleaned_greeting and re.fullmatch(
        r"(היי+|הי+|שלום|אהלן|הלו|בוקר טוב|צהריים טובים|ערב טוב|לילה טוב|שבוע טוב|מה נשמע|מה קורה|מה שלומך|מה שלומכם|hi+|hello|hey)"
        r"(\s+(מיה|אדר|אדר 26|שלום|היי+|הי+|בוקר טוב|צהריים טובים|ערב טוב|מה נשמע|מה קורה|מה שלומך|מה שלומכם|לכם|חברים))?",
        cleaned_greeting,
    ):
        return "greeting"

    is_stock_question = bool(
        re.search(r'(מלאי|במלאי|למלאי|מק"ט|מקט|מכולה|צפי הגעה)', t)
    )
    is_price_question = bool(re.search(r"(מחיר|כמה עולה|עלות|הצעת מחיר)", t))

    if re.search(
        r"(מתי הנהג|מתי מגיע הנהג|מתי יגיע הנהג|איפה הנהג|איפה המשאית|מתי המשאית|מתי מגיעה המשאית|עדיין לא קיבלתי|לא קיבלתי את הסחורה|טרם קיבלתי|הנהג לא הגיע|לא הגיעה הסחורה|הסחורה לא הגיעה|איפה המשלוח|המשלוח מתעכב)",
        t,
    ):
        return "driver_eta"
    if not is_price_question and re.search(
        r"(כמה משטחים|מספר משטחים|משטחים בהזמנה|משטחים מחר|משטחים יוצאים|\bמשטחים\b)",
        t,
    ):
        return "pallets_count"
    if re.search(
        r"(לאיזה כתובת|לאיזו כתובת|כתובת משלוח|כתובת האספקה|לאן נשלח|לאן מגיע)",
        t,
    ):
        return "delivery_address"
    if re.search(
        r"(מתי קיבלתי|מתי הגיע המשלוח האחרון|מתי היה המשלוח האחרון|הזמנות שנשלחו|הזמנות שכבר נשלחו|הזמנות שסופקו|היסטוריית משלוחים|מתי סופקה|מתי סופק|סופקו|משלוח אחרון)",
        t,
    ):
        return "past_deliveries"
    if not is_stock_question and re.search(
        r"(באיזה תאריך|מתי אני מקבל|מתי מגיע|תאריך אספקה|מתי ההזמנה|מתי תגיע ההזמנה|מתי אקבל|מתי האספקה)",
        t,
    ):
        return "delivery_date"
    if re.search(r"(מספר הקצאה|הקצאה|אישור רשות המיסים)", t):
        return "allocation_number"
    if re.search(
        r"(חוסר|חסר לי|חסרים|חסר בקרטון|קרטון חסר|עודף|עודפים|זיכוי|לזכות|מזכים|מזכה|זיכיתם|הנחה|פגום|שבור|תקול|טעות בחשבון|טעות בחיוב)",
        t,
    ):
        return "issue_or_credit"
    if re.search(
        r"(נציג אנושי|דבר עם נציג|לדבר עם נציג|דבר עם נציגה|לדבר עם נציגה|נציג שירות|שיחה עם נציג|להעביר לנציג|תעביר.*נציג|רוצה נציג|אפשר נציג|מבקש נציג|בן אדם|אדם אמיתי|שיחזרו אלי|תחזרו אלי|לחזור אלי|שירות לקוחות|דבר עם המשרד|לדבר עם המשרד|דבר עם מישהו|לדבר עם מישהו|מענה אנושי)",
        t,
    ):
        return "human_agent_request"
    if re.search(r"(חשבונית|חשבוניות|כרטסת|חוב|חובות|יתרה|קבלה|קבלות)", t):
        return "invoice_or_ledger"
    if re.search(
        r"(רוצה להזמין|להזמין|הזמנה חדשה|תוסיף לי להזמנה|פתח הזמנה|תעשה לי הזמנה)", t
    ):
        return "new_order_request"
    if re.search(r"(מחיר|כמה עולה|עלות|הצעת מחיר|הזמנה שלי|הזמנות שלי|pdf|אקסל|excel)", t):
        return "order_export_or_price"
    return "stock_or_eta"


def sanitize_outbound_reply(reply: str | None) -> str:
    txt = str(reply or "").strip()
    for marker in FORBIDDEN_OUTPUT_MARKERS:
        txt = re.sub(re.escape(marker), "[מוסתר]", txt, flags=re.IGNORECASE)
    return txt[:3500]


def verify_meta_signature(
    raw_body: bytes, signature_header: str | None, app_secret: str
) -> bool:
    if not app_secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    digest = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature_header, f"sha256={digest}")
