"""מסווג כוונות היברידי (Google Gemini כברירת מחדל או OpenAI) עם Fallback דטרמיניסטי ל-Regex.

עקרונות עבודה:
- חוקי מערכת קשיחים (כפתורי תבנית, תגובה לתבנית הערות אספקה) נבדקים לפני כל קריאה ל-AI.
- המודל (ברירת מחדל: `gemini-3.5-flash-lite` עם `thinkingLevel="MINIMAL"`) מחזיר JSON קשיח בלבד.
- אין שליחה של פרטי לקוח, מספרי טלפון או נתוני Airtable ל-AI — רק טקסט קצר של ההודעות האחרונות.
- בכל שגיאת רשת, Timeout, חוסר במפתח או רמת ביטחון נמוכה — מתבצעת נפילה אוטומטית ובטוחה ל-Regex.
- אפס תלויות חיצוניות (משתמש ב-`urllib.request` בלבד, בדומה לשאר הקוד בחבילה).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Sequence

from .config import AgentSettings
from .phone_utils import classify_intent as classify_intent_regex

VALID_INTENTS: tuple[str, ...] = (
    "greeting",
    "driver_eta",
    "pallets_count",
    "delivery_address",
    "delivery_date",
    "past_deliveries",
    "allocation_number",
    "issue_or_credit",
    "invoice_or_ledger",
    "new_order_request",
    "order_export_or_price",
    "stock_or_eta",
)

_OPENAI_REASONING_PREFIXES: tuple[str, ...] = ("gpt-5", "gpt-6", "o1", "o3", "o4")

_SYSTEM_INSTRUCTIONS = """אתה מסווג כוונות (Intent Router) עבור סוכן הוואטסאפ של חברת אדר שמואל 26 בע"מ (סיטונאות והפצה ללקוחות עסקיים).
תפקידך להחזיר אך ורק JSON תקין לפי הסכמה, המסווג את ההודעה האחרונה של הלקוח לאחת מ-12 הכוונות המותרות.

הגדרות הכוונות (בחר את המדויקת ביותר):
0. "greeting": הלקוח שלח ברכה או פנייה ראשונית בלבד ללא שאלה או בקשה עדיין (למשל "היי", "שלום", "בוקר טוב", "מה נשמע", "היי מיה"). חשוב: אם ההודעה כוללת גם ברכה וגם שאלה/בקשה (למשל "היי, מתי מגיע הנהג?") — אל תבחר "greeting", אלא את הכוונה של השאלה עצמה!
1. "driver_eta": הלקוח שואל איפה הנהג / המשאית / המשלוח של היום, מתי הנהג מגיע היום, או מדווח שהסחורה/המשלוח טרם הגיעו או מתעכבים היום.
2. "pallets_count": הלקוח שואל כמה משטחים יש בהזמנה או במשלוח שלו (לא שאלה על מחיר של משטחים!).
3. "delivery_address": הלקוח שואל לאיזו כתובת / סניף נשלחת ההזמנה או מה כתובת האספקה הרשומה.
4. "delivery_date": הלקוח שואל בלשון עתיד/הווה מתי הוא יקבל הזמנה פתוחה שממתינה לאספקה (למשל "מתי אקבל את ההזמנה?", "מתי האספקה הקרובה?", "באיזה תאריך תגיע ההזמנה?"). חשוב: אם שואל מתי מוצר/מק"ט/מכולה מגיעים למלאי — זה "stock_or_eta".
5. "past_deliveries": הלקוח שואל על העבר — מתי קיבל סחורה, מתי היה המשלוח האחרון, או מבקש לראות הזמנות שכבר נשלחו / הועמסו / סופקו (למשל "מתי קיבלתי ממכם סחורה?", "אני מתכוון על הזמנות שנשלחו", "מתי היה המשלוח האחרון?", "היסטוריית משלוחים").
6. "allocation_number": הלקוח מבקש מספר הקצאה לחשבונית או אישור רשות המיסים.
7. "issue_or_credit": הלקוח מדווח על חוסר, עודף, מוצר פגום/שבור/תקול, טעות בחיוב, או מבקש זיכוי או הנחה.
8. "invoice_or_ledger": הלקוח מבקש חשבונית, קבלה, כרטסת, בירור חוב או יתרה.
9. "new_order_request": הלקוח רוצה לבצע הזמנה חדשה או להוסיף פריטים להזמנה.
10. "order_export_or_price": הלקוח שואל מחיר/עלות של מוצר או מבקש לראות/לייצא את ההזמנות שלו (PDF / אקסל).
11. "stock_or_eta": שאלות מלאי, זמינות מוצר, צפי הגעת מוצר/מכולה למלאי, תמונת מוצר, או כל שאלה כללית אחרת שמתאימה לטיפול שרת האתר.

כללים נוספים:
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
class IntentClassification:
    intent: str
    source: str  # "rule" | "gemini" | "openai" | "regex"
    confidence: float = 1.0
    asks_tomorrow: bool = False
    fallback_reason: str | None = None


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

        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": _SYSTEM_INSTRUCTIONS}]},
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
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _call_openai(
        self,
        text: str,
        recent_messages: Sequence[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        model = (self.s.openai_model or "gpt-6-luna").strip()
        payload: dict[str, Any] = {
            "model": model,
            "instructions": _SYSTEM_INSTRUCTIONS,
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

    def classify(
        self,
        text: str,
        *,
        message_type: str = "text",
        is_delivery_note_template_reply: bool = False,
        recent_messages: Sequence[dict[str, Any]] | None = None,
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
                intent=classify_intent_regex(
                    clean,
                    message_type=message_type,
                    is_delivery_note_template_reply=is_delivery_note_template_reply,
                ),
                source="regex",
                asks_tomorrow=asks_tomorrow_regex,
                fallback_reason="ai_unconfigured",
            )

        # 3. סיווג מבוסס Gemini / OpenAI עם Fallback בטוח ל-Regex
        try:
            if prov == "gemini":
                raw_resp = self._call_gemini(clean, recent_messages=recent_messages)
                output_text = _extract_gemini_text(raw_resp)
            else:
                raw_resp = self._call_openai(clean, recent_messages=recent_messages)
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

            if confidence < self.s.openai_min_confidence:
                return IntentClassification(
                    intent=classify_intent_regex(
                        clean,
                        message_type=message_type,
                        is_delivery_note_template_reply=is_delivery_note_template_reply,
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
            intent=classify_intent_regex(
                clean,
                message_type=message_type,
                is_delivery_note_template_reply=is_delivery_note_template_reply,
            ),
            source="regex",
            confidence=0.0,
            asks_tomorrow=asks_tomorrow_regex,
            fallback_reason=reason,
        )


# שמירה על תאימות לאחור לשם המחלקה הקודם
OpenAIIntentClassifier = HybridIntentClassifier
