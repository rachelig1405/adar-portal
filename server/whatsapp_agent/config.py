"""הגדרות וקבועים לסוכן הוואטסאפ של פורטל העובדים (אדר שמואל 26).

כל הטוקנים והסיסמאות נטענים אך ורק ממשתני הסביבה (Render Environment Variables).
אין לשמור אף סיסמה או טוקן בתוך הקוד או ב-Git.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


DEFAULT_IGNORED_PHONES: tuple[str, ...] = (
    "0502960511",
    "0532720500",
    "0533387337",
)

# שדות Airtable המותרים לקריאה בלבד (אימות קפדני: אפס זמני ליקוט / עובדים / עלויות / לקוחות אחרים)
ALLOWED_AIRTABLE_CUSTOMER_FIELDS: tuple[str, ...] = (
    "מספר לקוח",
    "שם לקוח",
    "שם איש קשר",
    "טלפון",
    "כתובת",
    "עיר",
    "סטטוס שיחה",
)

ALLOWED_AIRTABLE_ORDER_READ_FIELDS: tuple[str, ...] = (
    "מספר הזמנה",
    "תאריך אספקה",
    "מספר לקוח",
    "שם לקוח",
    "טלפון",
    "כתובת",
    "עיר",
    "סטטוס",
    "כמות משטחים",
    "הערות אספקה",
    "אישור אספקה",
    "סטטוס שיחה",
    "בצפי",
)

# השדה היחיד שמותר לכתוב אליו כתגובה במלל חופשי לתבנית הערות אספקה
ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS: tuple[str, ...] = ("הערות אספקה",)

# סטטוסים שאינם מוצגים לשאלות "מתי אקבל את ההזמנה?"
EXCLUDED_OPEN_DELIVERY_STATUSES: frozenset[str] = frozenset({"הועמס", "נשלח ללקוח"})

# שדות פנימיים שלעולם אסור שייכנסו לתשובת לקוח
FORBIDDEN_OUTPUT_MARKERS: tuple[str, ...] = (
    "cost_price",
    "AIRTABLE_TOKEN",
    "COMAX_LOGIN_PASSWORD",
    "WHATSAPP_CLOUD_TOKEN",
    "WHATSAPP_BOT_SECRET",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "SMTP_PASS",
    "שעת התחלה",
    "שעת סיום",
    "זמן ליקוט",
    "שם עובד",
)


@dataclass(frozen=True)
class AgentSettings:
    airtable_token: str = ""
    airtable_base_id: str = "appnBhDHcxBBWPi4t"
    airtable_orders_table: str = "tblMA8bZIRPSTy5QG"
    airtable_customers_table: str = "tblCdKc1hY4K4hko7"
    enable_airtable_note_write: bool = True
    enable_airtable_status_write: bool = True

    # ניהול מחזור חיי שיחה (פתיחה ב-"אוטומטי" ואיפוס לריק לאחר חוסר פעילות)
    conversation_inactivity_timeout_minutes: int = 60
    inactivity_sweep_interval_seconds: int = 60
    enable_inactivity_sweeper: bool = True

    # חיבור למנוע האתר adar26.co.il (מלאי, צפי הגעה, תמונת מוצר, מחיר לקוח, הזמנות, TaxInvoiceSales)
    site_api_url: str = "https://adar26.co.il/api/webhooks/ai-bot"
    site_bot_secret: str = ""

    # מסווג כוונות היברידי (Gemini כברירת מחדל או OpenAI, עם Fallback אוטומטי ל-Regex)
    ai_provider: str = "auto"  # "auto" (מעדיף Gemini אם קיים מפתח) | "gemini" | "openai"
    enable_ai_intent_classifier: bool = True
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_thinking_level: str = "MINIMAL"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"
    openai_reasoning_effort: str = "none"
    openai_classifier_timeout_sec: float = 5.0
    openai_min_confidence: float = 0.65
    openai_api_base_url: str = "https://api.openai.com/v1"

    # אבטחת endpoints של הפורטל (Make / UI נציגה / Meta)
    portal_make_secret: str = ""
    portal_admin_api_key: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_cloud_token: str = ""
    whatsapp_phone_id: str = ""
    whatsapp_mss_rep_phone: str = ""

    # התראות מייל למשרד
    office_alert_email: str = "adarshmuel26@gmail.com"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = "אדר שמואל 26 בע״מ - משרד <adarshmuel26@gmail.com>"

    # אחסון שיחות ופניות מ.ס.ש
    sqlite_db_path: str = "whatsapp_agent.db"

    # מספרי טלפון נוספים להתעלמות (מופרדים בפסיק)
    extra_ignored_phones: tuple[str, ...] = field(default_factory=tuple)

    @property
    def airtable_configured(self) -> bool:
        return bool(
            self.airtable_token
            and self.airtable_base_id
            and self.airtable_orders_table
            and self.airtable_customers_table
        )

    @property
    def meta_send_configured(self) -> bool:
        return bool(self.whatsapp_cloud_token and self.whatsapp_phone_id)

    @property
    def site_api_configured(self) -> bool:
        return bool(self.site_api_url and self.site_bot_secret)

    @property
    def active_ai_provider(self) -> str:
        if not self.enable_ai_intent_classifier:
            return "none"
        pref = (self.ai_provider or "auto").strip().lower()
        if pref == "gemini":
            return "gemini" if self.gemini_api_key else "none"
        if pref == "openai":
            return "openai" if self.openai_api_key else "none"
        # מצב auto: מעדיף Gemini אם מוגדר מפתח, אחרת OpenAI
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "none"

    @property
    def active_ai_model(self) -> str:
        prov = self.active_ai_provider
        if prov == "gemini":
            return self.gemini_model
        if prov == "openai":
            return self.openai_model
        return ""

    @property
    def ai_classifier_configured(self) -> bool:
        return self.active_ai_provider in {"gemini", "openai"}

    @property
    def openai_classifier_configured(self) -> bool:
        return bool(self.openai_api_key and self.enable_ai_intent_classifier)

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and (not self.smtp_user or self.smtp_pass))


def _bool_env(name: str, default: bool = False) -> bool:
    val = os.getenv(name, "").strip().lower()
    if not val:
        return default
    return val in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def load_settings_from_env() -> AgentSettings:
    raw_extra = os.getenv("WHATSAPP_IGNORED_PHONES", "").strip()
    extra = tuple(p.strip() for p in raw_extra.replace(";", ",").split(",") if p.strip())
    port_raw = os.getenv("SMTP_PORT", "587").strip()
    port = int(port_raw) if port_raw.isdigit() else 587

    timeout_sec = _float_env(
        "AI_CLASSIFIER_TIMEOUT_SEC",
        _float_env("OPENAI_CLASSIFIER_TIMEOUT_SEC", 5.0),
    )
    min_conf = _float_env(
        "AI_MIN_CONFIDENCE",
        _float_env("OPENAI_MIN_CONFIDENCE", 0.65),
    )

    return AgentSettings(
        airtable_token=os.getenv("AIRTABLE_TOKEN", "").strip(),
        airtable_base_id=os.getenv("AIRTABLE_BASE_ID", "appnBhDHcxBBWPi4t").strip(),
        airtable_orders_table=os.getenv("AIRTABLE_ORDERS_TABLE", "tblMA8bZIRPSTy5QG").strip(),
        airtable_customers_table=os.getenv("AIRTABLE_CUSTOMERS_TABLE", "tblCdKc1hY4K4hko7").strip(),
        enable_airtable_note_write=_bool_env("ENABLE_AIRTABLE_NOTE_WRITE", True),
        enable_airtable_status_write=_bool_env("ENABLE_AIRTABLE_STATUS_WRITE", True),
        conversation_inactivity_timeout_minutes=_int_env(
            "CONVERSATION_INACTIVITY_TIMEOUT_MINUTES", 60, minimum=1
        ),
        inactivity_sweep_interval_seconds=_int_env(
            "INACTIVITY_SWEEP_INTERVAL_SECONDS", 60, minimum=5
        ),
        enable_inactivity_sweeper=_bool_env("ENABLE_INACTIVITY_SWEEPER", True),
        site_api_url=os.getenv(
            "ADAR26_SITE_API_URL", "https://adar26.co.il/api/webhooks/ai-bot"
        ).strip(),
        site_bot_secret=os.getenv("WHATSAPP_BOT_SECRET", "").strip(),
        ai_provider=os.getenv("AI_PROVIDER", "auto").strip().lower() or "auto",
        enable_ai_intent_classifier=_bool_env("ENABLE_AI_INTENT_CLASSIFIER", True),
        gemini_api_key=(
            os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        ).strip(),
        gemini_model=(
            os.getenv("GEMINI_INTENT_MODEL")
            or os.getenv("GEMINI_MODEL")
            or "gemini-3.5-flash-lite"
        ).strip(),
        gemini_thinking_level=os.getenv("GEMINI_THINKING_LEVEL", "MINIMAL").strip().upper(),
        gemini_api_base_url=os.getenv(
            "GEMINI_API_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
        ).strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=(
            os.getenv("OPENAI_INTENT_MODEL")
            or os.getenv("OPENAI_MODEL")
            or "gpt-6-luna"
        ).strip(),
        openai_reasoning_effort=os.getenv("OPENAI_REASONING_EFFORT", "none").strip(),
        openai_classifier_timeout_sec=timeout_sec,
        openai_min_confidence=min_conf,
        openai_api_base_url=os.getenv("OPENAI_API_BASE_URL", "https://api.openai.com/v1").strip(),
        portal_make_secret=os.getenv("PORTAL_MAKE_SECRET", os.getenv("WHATSAPP_BOT_SECRET", "")).strip(),
        portal_admin_api_key=os.getenv("PORTAL_AGENT_API_KEY", "").strip(),
        whatsapp_verify_token=os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip(),
        whatsapp_app_secret=os.getenv("WHATSAPP_APP_SECRET", "").strip(),
        whatsapp_cloud_token=os.getenv("WHATSAPP_CLOUD_TOKEN", "").strip(),
        whatsapp_phone_id=os.getenv("WHATSAPP_PHONE_ID", "").strip(),
        whatsapp_mss_rep_phone=os.getenv("WHATSAPP_MSS_REP_PHONE", "").strip(),
        office_alert_email=os.getenv("WHATSAPP_OFFICE_ALERT_EMAIL", "adarshmuel26@gmail.com").strip(),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=port,
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_pass=(os.getenv("SMTP_PASSWORD") or os.getenv("SMTP_PASS") or "").strip(),
        smtp_from=os.getenv(
            "EMAIL_FROM", "אדר שמואל 26 בע״מ - משרד <adarshmuel26@gmail.com>"
        ).strip(),
        sqlite_db_path=os.getenv("WHATSAPP_AGENT_DB_PATH", "whatsapp_agent.db").strip(),
        extra_ignored_phones=extra,
    )
