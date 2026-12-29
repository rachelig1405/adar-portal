"""מסווג כוונות היברידי (Google Gemini כברירת מחדל או OpenAI) עם Fallback דטרמיניסטי ל-Regex.

עקרונות עבודה:
- חוקי מערכת קשיחים (כפתורי תבנית, תגובה מפורשת לתבנית הערות אספקה) נבדקים לפני כל קריאה ל-AI.
- המודל (ברירת מחדל: `gemini-3.5-flash-lite` עם `thinkingLevel="MINIMAL"`) מחזיר JSON קשיח בלבד.
- כאשר יש ללקוח הזמנה פתוחה שממתינה לתגובה לתבנית אספקה (אישור כן/לא, שעות אספקה, או תאריך חלופי),
  מועבר הקשר קצר ל-AI כדי להפריד במדויק בין תגובה לתבנית לבין שאלה רגילה לסוכן.
- אין שליחה של פרטי לקוח, מספרי טלפון או נתוני Airtable רגישים ל-AI.
- בכל שגיאת רשת, Timeout, חוסר במפתח או רמת ביטחון נמוכה — מתבצעת נפילה אוטומטית ובטוחה ל-Regex.
- אפס תלויות חיצוניות (משתמש ב-`urllib.request` בלבד, בדומה לשאר הקוד בחבילה).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Sequence

from .config import AgentSettings
from .phone_utils import classify_intent as classify_intent_regex

DELIVERY_FLOW_INTENTS: frozenset[str] = frozenset(
    {
        "delivery_approval_yes",
        "delivery_approval_no",
        "delivery_hours_reply",
        "delivery_reschedule_reply",
        "delivery_extra_note",
    }
)

VALID_INTENTS: tuple[str, ...] = (
    "greeting",
    "driver_eta",
    "pallets_count",
    "delivery_address",
    "delivery_date",
    "past_deliveries",
    "allocation_number",
    "human_agent_request",
    "issue_or_credit",
    "invoice_or_ledger",
    "new_order_request",
    "order_export_or_price",
    "stock_or_eta",
    "delivery_approval_yes",
    "delivery_approval_no",
    "delivery_hours_reply",
    "delivery_reschedule_reply",
    "delivery_extra_note",
)

_OPENAI_REASONING_PREFIXES: tuple[str, ...] = ("gpt-5", "gpt-6", "o1", "o3", "o4")

_SYSTEM_INSTRUCTIONS = """אתה מסווג כוונות (Intent Router) עבור סוכן הוואטסאפ של חברת אדר שמואל 26 בע"מ (סיטונאות והפצה ללקוחות עסקיים).
תפקידך להחזיר אך ורק JSON תקין לפי הסכמה, המסווג את ההודעה האחרונה של הלקוח לאחת מ-18 הכוונות המותרות.

הגדרות הכוונות הרגילות של הסוכן:
0. "greeting": הלקוח שלח ברכה או פנייה ראשונית בלבד ללא שאלה או בקשה עדיין (למשל "היי", "שלום", "בוקר טוב", "מה נשמע", "היי אדר"). חשוב: אם ההודעה כוללת גם ברכה וגם שאלה/בקשה (למשל "היי, מתי מגיע הנהג?") — אל תבחר "greeting", אלא את הכוונה של השאלה עצמה!
1. "driver_eta": הלקוח שואל איפה הנהג / המשאית / המשלוח של היום, מתי הנהג מגיע היום, או מדווח שהסחורה/המשלוח טרם הגיעו או מתעכבים היום.
2. "pallets_count": הלקוח שואל כמה משטחים יש בהזמנה או במשלוח שלו (לא שאלה על מחיר של משטחים!).
3. "delivery_address": הלקוח שואל לאיזו כתובת / סניף נשלחת ההזמנה או מה כתובת האספקה הרשומה.
4. "delivery_date": הלקוח שואל בלשון עתיד/הווה מתי הוא יקבל הזמנה פתוחה שממתינה לאספקה (למשל "מתי אקבל את ההזמנה?", "מתי האספקה הקרובה?", "באיזה תאריך תגיע ההזמנה?"). חשוב: אם שואל מתי מוצר/מק"ט/מכולה מגיעים למלאי — זה "stock_or_eta".
5. "past_deliveries": הלקוח שואל על העבר — מתי קיבל סחורה, מתי היה המשלוח האחרון, או מבקש לראות הזמנות שכבר נשלחו / הועמסו / סופקו (למשל "מתי קיבלתי ממכם סחורה?", "אני מתכוון על הזמנות שנשלחו", "מתי היה המשלוח האחרון?", "היסטוריית משלוחים").
6. "allocation_number": הלקוח מבקש מספר הקצאה לחשבונית או אישור רשות המיסים.
7. "human_agent_request": הלקוח מבקש לדבר עם נציג אנושי, משרד, שירות לקוחות או שיחזרו אליו (למשל "אני רוצה לדבר עם נציג אנושי", "אפשר נציג?", "תעבירו אותי לנציג", "אני רוצה בן אדם", "אפשר שיחזרו אלי?", "לדבר עם המשרד"). חשוב: אל תסווג בקשה כללית לנציג בתור "issue_or_credit" אם הלקוח לא דיווח על חוסר/זיכוי/הנחה!
8. "issue_or_credit": הלקוח מדווח על חוסר, עודף, מוצר פגום/שבור/תקול, טעות בחיוב, או מבקש זיכוי או הנחה.
9. "invoice_or_ledger": הלקוח מבקש חשבונית, קבלה, כרטסת, בירור חוב או יתרה.
10. "new_order_request": הלקוח רוצה לבצע הזמנה חדשה או להוסיף פריטים להזמנה.
11. "order_export_or_price": הלקוח שואל מחיר/עלות של מוצר או מבקש לראות/לייצא את ההזמנות שלו (PDF / אקסל).
12. "stock_or_eta": שאלות מלאי, זמינות מוצר, צפי הגעת מוצר/מכולה למלאי, תמונת מוצר, או כל שאלה כללית אחרת שמתאימה לטיפול שרת האתר.

הגדרות 5 כוונות תגובה לתבנית אספקה (בחר בהן **רק** אם צוין בהקשר המערכת שיש שלב אספקה ממתין תואם, והודעת הלקוח אכן עונה לו ולא שואלת שאלה רגילה לסוכן!):
13. "delivery_approval_yes": הלקוח מאשר במלל חופשי את מועד האספקה המוצע (למשל "כן", "מאושר", "מאשר", "בסדר גמור", "אחלה תודה מאשר") כאשר השלב הממתין הוא "awaiting_approval".
14. "delivery_approval_no": הלקוח מסרב או לא מאשר את מועד האספקה המוצע (למשל "לא", "לא מתאים", "אי אפשר בשני", "תעבירו ליום אחר") כאשר השלב הממתין הוא "awaiting_approval".
15. "delivery_hours_reply": הלקוח משיב מהן שעות האספקה הנוחות לו או הערת קבלה (למשל "8:00-12:00", "בין 11 ל-14", "אחרי 9", "בבוקר עד 10") כאשר השלב הממתין הוא "awaiting_hours".
16. "delivery_reschedule_reply": הלקוח משיב לאיזה תאריך או יום חלופי הוא מבקש להעביר את האספקה (למשל "יום רביעי", "30/12", "שבוע הבא", "מחרתיים") כאשר השלב הממתין הוא "awaiting_new_date".
17. "delivery_extra_note": הלקוח מוסיף הערה נוספת לנהג או לאספקה לאחר שכבר ענה לתבנית (למשל "רק שהנהג יתקשר חצי שעה מראש", "להיכנס מהשער האחורי", "להתקשר לפני שמגיעים", "להשאיר אצל השומר") כאשר השלב הוא "additional_note".

כללים נוספים:
- אם הלקוח שואל שאלה רגילה (כמו "כמה משטחים זה?", "איפה הנהג?", "מה המחיר?", "יש במלאי?", "אפשר לדבר עם נציג?") — גם אם יש שלב אספקה ממתין, בחר את כוונת השאלה הרגילה (לא כוונת תבנית!).
- השתמש בהקשר של ההודעות הקודמות (אם סופקו) כדי להבין הודעות המשך קצרות כמו "ומחר?", "וכמה משטחים?", "ולאן זה נשלח?".
- סמן "asks_tomorrow": true רק אם הלקוח מתייחס במפורש לאספקה של מחר (למשל "מחר", "למחר", "ומחר?").
- תן "confidence" ריאלי בין 0.0 ל-1.0. אם ההודעה מעורפלת או לא ברורה, תן confidence נמוך (מתחת ל-0.65).
"""

_OPENAI_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {
            "type": "string",
            "enum": list(VALID_INTENTS),
        },
        "confidence": {
            "type": "number",
        },
        "asks_tomorrow": {
            "type": "boolean",
        },
    },
    "required": ["intent", "confidence", "asks_tomorrow"],
}

_GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "intent": {
            "type": "STRING",
            "enum": list(VALID_INTENTS),
        },
        "confidence": {
            "type": "NUMBER",
        },
        "asks_tomorrow": {
            "type": "BOOLEAN",
        },
    },
    "required": ["intent", "confidence", "asks_tomorrow"],
}


@dataclass(frozen=True)
class DeliveryFlowContext:
    stage: str  # "awaiting_approval" | "awaiting_hours" | "awaiting_new_date" | "additional_note"
    order_record_id: str
    order_number: str
    delivery_date_he: str
    has_active_agent_chat: bool = False


@dataclass(frozen=True)
class IntentClassification:
    intent: str
    source: str  # "rule" | "gemini" | "openai" | "regex"
    confidence: float = 1.0
    asks_tomorrow: bool = False
    fallback_reason: str | None = None


def _expected_delivery_intents(ctx: DeliveryFlowContext | None) -> frozenset[str]:
    if not ctx:
        return frozenset()
    if ctx.stage == "awaiting_approval":
        # לקוח שקיבל תבנית אישור אספקה לעיתים עונה כבר בשלב הראשון בשעות/הערת נהג
        # (למשל "שיבוא מוקדם", "אחרי 10", "שהנהג יתקשר") או בתאריך חלופי ("תעבירו לרביעי")
        return DELIVERY_FLOW_INTENTS
    if ctx.stage == "awaiting_hours":
        return frozenset({"delivery_hours_reply", "delivery_extra_note", "delivery_reschedule_reply"})
    if ctx.stage == "awaiting_new_date":
        return frozenset({"delivery_reschedule_reply", "delivery_extra_note"})
    if ctx.stage == "additional_note":
        return frozenset({"delivery_extra_note", "delivery_hours_reply", "delivery_reschedule_reply"})
    return frozenset()


def _format_delivery_context_instructions(ctx: DeliveryFlowContext | None) -> str:
    if not ctx:
        return (
            "\n\nהקשר תבנית אספקה נוכחי: אין כרגע שלב תבנית אספקה ממתין. "
            "לכן אסור לבחור באף אחת מהכוונות delivery_approval_yes / delivery_approval_no / "
            "delivery_hours_reply / delivery_reschedule_reply / delivery_extra_note."
        )
    if ctx.stage == "awaiting_approval":
        extra = (
            "שים לב: יש שיחה פעילה כרגע עם הסוכנת אדר — לכן בחר delivery_approval_yes/no רק אם הלקוח "
            "מתייחס במפורש לאישור או דחיית האספקה (כמו 'מאושר', 'מאשר את האספקה', 'לא מתאים בשני')."
            if ctx.has_active_agent_chat
            else "אין כרגע שיחה פעילה עם הסוכנת אדר — לכן גם תשובה קצרה כמו 'כן', 'מאושר', 'לא', 'אי אפשר' היא תגובה לתבנית אישור האספקה."
        )
        return (
            f"\n\nהקשר תבנית אספקה נוכחי: שלב=awaiting_approval להזמנה {ctx.order_number} "
            f"(תאריך אספקה מוצע {ctx.delivery_date_he}). השאלה שנשלחה בתבנית: 'האם מאושר? כן/לא'. "
            f"{extra} "
            "חשוב מאוד: אם הלקוח עונה כבר עכשיו עם העדפת שעות או הערה לנהג (למשל 'שיבוא מוקדם', "
            "'בבוקר בבקשה', 'אחרי 10', 'כן רק שיתקשר לפני', 'להשאיר אצל השומר') — בחר "
            "delivery_hours_reply או delivery_extra_note (זה נחשב כאישור + שמירת ההערה). "
            "אם הלקוח מבקש להעביר לתאריך/יום אחר כבר בהודעה הזו (למשל 'תעבירו ליום רביעי', 'עדיף שבוע הבא') — "
            "בחר delivery_reschedule_reply. "
            "אם הלקוח שואל שאלה רגילה לסוכן (משטחים, מלאי, מחיר, נהג, חשבונית, זיכוי, נציג וכו') — "
            "בחר את כוונת השאלה הרגילה."
        )
    if ctx.stage == "awaiting_hours":
        return (
            f"\n\nהקשר תבנית אספקה נוכחי: שלב=awaiting_hours להזמנה {ctx.order_number} "
            f"(תאריך אספקה {ctx.delivery_date_he}). הלקוח אישר את האספקה ונשאל: "
            "'מהן שעות האספקה הנוחות לך? (8:00-12:00 / 9:00-13:00 / 10:00-14:00 או בהודעה)'. "
            "אם ההודעה מציינת שעות/חלון זמן/הערת קבלה (למשל 'בין 11 ל-14', 'אחרי 9', 'בבוקר', 'שיבוא מוקדם') — "
            "בחר delivery_hours_reply. אם זו שאלה רגילה לסוכן — בחר את כוונת השאלה הרגילה."
        )
    if ctx.stage == "awaiting_new_date":
        return (
            f"\n\nהקשר תבנית אספקה נוכחי: שלב=awaiting_new_date להזמנה {ctx.order_number} "
            f"(תאריך מקורי {ctx.delivery_date_he}). הלקוח השיב 'לא' לאישור האספקה ונשאל: "
            "'לאיזה תאריך תרצה?'. אם ההודעה מציינת יום/תאריך חלופי או בקשת דחייה "
            "(למשל 'יום רביעי', '30/12', 'שבוע הבא', 'מחרתיים') — בחר delivery_reschedule_reply. "
            "אם זו שאלה רגילה לסוכן — בחר את כוונת השאלה הרגילה."
        )
    if ctx.stage == "additional_note":
        return (
            f"\n\nהקשר תבנית אספקה נוכחי: שלב=additional_note להזמנה {ctx.order_number} "
            f"(תאריך אספקה {ctx.delivery_date_he}). הלקוח כבר ענה על תבנית האספקה והוזנו הערות. "
            "אם ההודעה הנוכחית היא הערה נוספת לנהג או לאספקה (למשל 'רק שהנהג יתקשר חצי שעה מראש', "
            "'שיבוא מוקדם', 'להיכנס מהשער האחורי', 'להתקשר לפני שמגיעים', 'להשאיר אצל השומר', 'עדכון שעות') — "
            "בחר delivery_extra_note. אם זו שאלה רגילה לסוכן (מלאי, משטחים, מחיר, זיכוי, מתי הנהג מגיע) — "
            "בחר את כוונת השאלה הרגילה."
        )
    return ""


_HOURS_FLOW_RE = re.compile(
    r"(\d{1,2}\s*[:.]\s*\d{2}|\d{1,2}\s*[-–]\s*\d{1,2}|בין\s*\d{1,2}|משעה\s*\d{1,2}|עד\s*שעה|עד\s*\d{1,2}|אחרי\s*\d{1,2}|לפני\s*\d{1,2}|בבוקר|בצהריים|אחה\"?צ|אחר הצהריים|מוקדם|מוקדמ|שיבוא|מאוחר|כל שעה|מתי שנוח)"
)
_EXTRA_NOTE_FLOW_RE = re.compile(
    r"(יתקשר|להתקשר|טלפון לפני|חצי שעה מראש|לפני שמגיע|מראש|שער אחורי|כניסה אחורית|מחסן|שומר|להשאיר|לפרוק|דלת|רמפה|מלגזה|הנהג י|שהנהג)"
)
_RESCHEDULE_FLOW_RE = re.compile(
    r"(\d{1,2}[./-]\d{1,2}|יום\s*(ראשון|שני|שלישי|רביעי|חמישי|שישי)|ראשון|שני|שלישי|רביעי|חמישי|שישי|מחר|מחרתיים|שבוע הבא|בעוד\s*\d+|בחודש הבא)"
)


def _classify_delivery_flow_regex(text: str, ctx: DeliveryFlowContext | None) -> str | None:
    """זיהוי Regex גיבוי לתגובות מלל חופשי לתבנית האספקה (רק כאשר יש הקשר ממתין תואם)."""
    if not ctx:
        return None
    t = (text or "").strip().lower()
    if not t:
        return None

    # אם זו שאלה מובהקת לסוכן — לא חוטפים לתבנית האספקה
    base_intent = classify_intent_regex(t)
    if base_intent != "stock_or_eta":
        return None

    clean = re.sub(r"[\s!?.,:;\"'״׳\-–—👍👌✅❌❤️🙏]+", " ", t).strip()

    if ctx.stage == "awaiting_approval":
        has_reject = bool(re.search(r"(לא מאשר|לא מתאים|אי אפשר|תדחו|תעבירו|דחיית אספקה|לא נוח|לדחות)", clean))
        if has_reject and _RESCHEDULE_FLOW_RE.search(t):
            return "delivery_reschedule_reply"
        if has_reject:
            return "delivery_approval_no"
        if _HOURS_FLOW_RE.search(t):
            return "delivery_hours_reply"
        if _EXTRA_NOTE_FLOW_RE.search(t):
            return "delivery_extra_note"
        if re.search(r"(מאשר|מאושר|מאשרים|כן מאושר|כן בסדר|סגור תודה)", clean):
            return "delivery_approval_yes"
        if not ctx.has_active_agent_chat:
            if re.fullmatch(r"(כן|כן תודה|אישור|בסדר|בסדר גמור|סגור|מעולה|מצוין|אוקיי|אוקי|ok|yes)", clean):
                return "delivery_approval_yes"
            if re.fullmatch(r"(לא|לא תודה|בטל|לדחות|no)", clean):
                return "delivery_approval_no"
        return None

    if ctx.stage == "awaiting_hours":
        if _HOURS_FLOW_RE.search(t):
            return "delivery_hours_reply"
        if _EXTRA_NOTE_FLOW_RE.search(t):
            return "delivery_extra_note"
        return None

    if ctx.stage == "awaiting_new_date":
        if _RESCHEDULE_FLOW_RE.search(t):
            return "delivery_reschedule_reply"
        return None

    if ctx.stage == "additional_note":
        if _EXTRA_NOTE_FLOW_RE.search(t) or _HOURS_FLOW_RE.search(t):
            return "delivery_extra_note"
        return None

    return None


def _extract_openai_text(data: dict[str, Any]) -> str:
    """חילוץ טקסט הפלט מתשובת OpenAI Responses API."""
    direct = data.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        for part in item.get("content") or []:
            if not isinstance(part, dict):
                continue
            if part.get("type") in {"output_text", "text"} and isinstance(part.get("text"), str):
                text = part["text"].strip()
                if text:
                    return text
    return ""


def _extract_gemini_text(data: dict[str, Any]) -> str:
    """חילוץ טקסט הפלט מתשובת Google Gemini generateContent API (תוך דילוג על חלקי thought)."""
    for cand in data.get("candidates") or []:
        if not isinstance(cand, dict):
            continue
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            if not isinstance(part, dict):
                continue
            if part.get("thought") is True:
                continue
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()
    return ""


class HybridIntentClassifier:
    def __init__(self, settings: AgentSettings) -> None:
        self.s = settings

    @property
    def provider(self) -> str:
        return self.s.active_ai_provider

    @property
    def configured(self) -> bool:
        return self.s.ai_classifier_configured

    def _build_gemini_contents(
        self,
        text: str,
        recent_messages: Sequence[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        if recent_messages:
            for msg in list(recent_messages)[-4:]:
                body = str(msg.get("text") or "").strip()[:400]
                if not body:
                    continue
                role = "user" if msg.get("direction") == "in" else "model"
                contents.append({"role": role, "parts": [{"text": body}]})
        contents.append({"role": "user", "parts": [{"text": text[:1000]}]})
        return contents

    def _build_openai_input(
        self,
        text: str,
        recent_messages: Sequence[dict[str, Any]] | None = None,
    ) -> list[dict[str, str]]:
        items: list[dict[str, str]] = []
        if recent_messages:
            for msg in list(recent_messages)[-4:]:
                body = str(msg.get("text") or "").strip()[:400]
                if not body:
                    continue
                role = "user" if msg.get("direction") == "in" else "assistant"
                items.append({"role": role, "content": body})
        items.append({"role": "user", "content": text[:1000]})
        return items

    def _call_gemini(
        self,
        text: str,
        recent_messages: Sequence[dict[str, Any]] | None = None,
        delivery_context: DeliveryFlowContext | None = None,
    ) -> dict[str, Any]:
        model = (self.s.gemini_model or "gemini-3.5-flash-lite").strip()
        generation_config: dict[str, Any] = {
            "maxOutputTokens": 256,
            "responseMimeType": "application/json",
            "responseSchema": _GEMINI_RESPONSE_SCHEMA,
        }
        model_lower = model.lower()
        thinking_level = (self.s.gemini_thinking_level or "").strip().upper()
        if model_lower.startswith("gemini-2.5"):
            generation_config["thinkingConfig"] = {"thinkingBudget": 0}
        elif thinking_level and model_lower.startswith(("gemini-3", "gemini-4", "gemini-helium")):
            generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

        instructions = _SYSTEM_INSTRUCTIONS + _format_delivery_context_instructions(delivery_context)
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": self._build_gemini_contents(text, recent_messages),
            "generationConfig": generation_config,
        }

        base_url = (
            self.s.gemini_api_base_url or "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/")
        url = f"{base_url}/models/{urllib.parse.quote(model, safe='')}:generateContent"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.s.gemini_api_key,
            },
            method="POST",
        )
        timeout = max(1.0, float(self.s.openai_classifier_timeout_sec or 5.0))
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code in {500, 503} and attempt == 0:
                    time.sleep(0.4)
                    continue
                raise
        raise RuntimeError("gemini_retry_exhausted")

    def _call_openai(
        self,
        text: str,
        recent_messages: Sequence[dict[str, Any]] | None = None,
        delivery_context: DeliveryFlowContext | None = None,
    ) -> dict[str, Any]:
        model = (self.s.openai_model or "gpt-6-luna").strip()
        instructions = _SYSTEM_INSTRUCTIONS + _format_delivery_context_instructions(delivery_context)
        payload: dict[str, Any] = {
            "model": model,
            "instructions": instructions,
            "input": self._build_openai_input(text, recent_messages),
            "max_output_tokens": 120,
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "whatsapp_intent_classification",
                    "strict": True,
                    "schema": _OPENAI_JSON_SCHEMA,
                }
            },
        }
        effort = (self.s.openai_reasoning_effort or "").strip().lower()
        if effort and model.lower().startswith(_OPENAI_REASONING_PREFIXES):
            payload["reasoning"] = {"effort": effort}

        base_url = (self.s.openai_api_base_url or "https://api.openai.com/v1").rstrip("/")
        req = urllib.request.Request(
            f"{base_url}/responses",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.s.openai_api_key}",
            },
            method="POST",
        )
        timeout = max(1.0, float(self.s.openai_classifier_timeout_sec or 5.0))
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _fallback_regex(
        self,
        clean: str,
        *,
        message_type: str,
        is_delivery_note_template_reply: bool,
        delivery_context: DeliveryFlowContext | None,
    ) -> str:
        flow_intent = _classify_delivery_flow_regex(clean, delivery_context)
        if flow_intent:
            return flow_intent
        return classify_intent_regex(
            clean,
            message_type=message_type,
            is_delivery_note_template_reply=is_delivery_note_template_reply,
        )

    def classify(
        self,
        text: str,
        *,
        message_type: str = "text",
        is_delivery_note_template_reply: bool = False,
        recent_messages: Sequence[dict[str, Any]] | None = None,
        delivery_context: DeliveryFlowContext | None = None,
    ) -> IntentClassification:
        # 1. חוקים דטרמיניסטיים קשיחים (אפס קריאה ל-AI)
        if message_type in {"button", "interactive"}:
            return IntentClassification(intent="template_button_passthrough", source="rule")
        if is_delivery_note_template_reply:
            return IntentClassification(intent="delivery_note_reply", source="rule")

        clean = (text or "").strip()
        asks_tomorrow_regex = "מחר" in clean

        if not clean:
            return IntentClassification(intent="stock_or_eta", source="rule")

        # 2. אם אף ספק AI לא מוגדר או כבוי — עבודה מלאה מול Regex
        prov = self.provider
        if prov == "none":
            return IntentClassification(
                intent=self._fallback_regex(
                    clean,
                    message_type=message_type,
                    is_delivery_note_template_reply=is_delivery_note_template_reply,
                    delivery_context=delivery_context,
                ),
                source="regex",
                asks_tomorrow=asks_tomorrow_regex,
                fallback_reason="ai_unconfigured",
            )

        # 3. סיווג מבוסס Gemini / OpenAI עם Fallback בטוח ל-Regex
        allowed_delivery = _expected_delivery_intents(delivery_context)
        try:
            if prov == "gemini":
                raw_resp = self._call_gemini(
                    clean,
                    recent_messages=recent_messages,
                    delivery_context=delivery_context,
                )
                output_text = _extract_gemini_text(raw_resp)
            else:
                raw_resp = self._call_openai(
                    clean,
                    recent_messages=recent_messages,
                    delivery_context=delivery_context,
                )
                output_text = _extract_openai_text(raw_resp)

            if not output_text:
                raise ValueError(f"empty_{prov}_output")

            parsed = json.loads(output_text)
            intent = str(parsed.get("intent") or "").strip()
            confidence = float(parsed.get("confidence", 0.0))
            confidence = max(0.0, min(1.0, confidence))
            asks_tomorrow = bool(parsed.get("asks_tomorrow", False)) or asks_tomorrow_regex

            if intent not in VALID_INTENTS:
                raise ValueError(f"invalid_intent:{intent}")

            # הגנה קשיחה: לא מאפשרים כוונת תבנית אם אינה תואמת לשלב הממתין בפועל
            if intent in DELIVERY_FLOW_INTENTS and intent not in allowed_delivery:
                return IntentClassification(
                    intent=self._fallback_regex(
                        clean,
                        message_type=message_type,
                        is_delivery_note_template_reply=is_delivery_note_template_reply,
                        delivery_context=delivery_context,
                    ),
                    source="regex",
                    confidence=confidence,
                    asks_tomorrow=asks_tomorrow,
                    fallback_reason="delivery_stage_mismatch",
                )

            if confidence < self.s.openai_min_confidence:
                return IntentClassification(
                    intent=self._fallback_regex(
                        clean,
                        message_type=message_type,
                        is_delivery_note_template_reply=is_delivery_note_template_reply,
                        delivery_context=delivery_context,
                    ),
                    source="regex",
                    confidence=confidence,
                    asks_tomorrow=asks_tomorrow,
                    fallback_reason="low_confidence",
                )

            return IntentClassification(
                intent=intent,
                source=prov,
                confidence=confidence,
                asks_tomorrow=asks_tomorrow,
            )
        except urllib.error.HTTPError as e:
            reason = f"{prov}_http_{e.code}"
            try:
                err_snippet = e.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                err_snippet = ""
            print(f"AI CLASSIFIER ERROR ({reason}): {err_snippet}", flush=True)
        except Exception as e:
            reason = f"{prov}_err_{type(e).__name__}"
            print(f"AI CLASSIFIER ERROR ({reason}): {e}", flush=True)

        return IntentClassification(
            intent=self._fallback_regex(
                clean,
                message_type=message_type,
                is_delivery_note_template_reply=is_delivery_note_template_reply,
                delivery_context=delivery_context,
            ),
            source="regex",
            confidence=0.0,
            asks_tomorrow=asks_tomorrow_regex,
            fallback_reason=reason,
        )


# שמירה על תאימות לאחור לשם המחלקה הקודם
OpenAIIntentClassifier = HybridIntentClassifier
