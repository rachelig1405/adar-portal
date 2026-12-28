"""ליבת התזמור של סוכן הוואטסאפ בפורטל העובדים (אדר שמואל 26 בע\"מ)."""

from __future__ import annotations

import re
import threading
import time
from typing import Any

from .airtable_client import AirtablePortalClient
from .config import (
    ALLOWED_AIRTABLE_ORDER_READ_FIELDS,
    EXCLUDED_OPEN_DELIVERY_STATUSES,
    AgentSettings,
)
from .email_alerts import OfficeEmailAlerter
from .intent_classifier import (
    DELIVERY_FLOW_INTENTS,
    DeliveryFlowContext,
    IntentClassification,
    OpenAIIntentClassifier,
)
from .phone_utils import (
    format_iso_date_he,
    is_ignored_phone,
    is_past_delivery_date,
    is_pure_thanks,
    normalize_israeli_phone,
    phones_match,
    sanitize_outbound_reply,
    today_israel_iso,
    tomorrow_israel_iso,
)
from .site_api_client import SiteApiClient
from .store import AgentStore
from .whatsapp_sender import MetaWhatsAppSender

WELCOME_GREETING_MESSAGE = "היי, כאן מיה הסוכנת הדיגיטלית של אדר 26 במה אוכל לעזור?"
WELCOME_INTRO_PREFIX = "היי, כאן מיה הסוכנת הדיגיטלית של אדר 26."
ACTIVE_GREETING_REPLY = "היי! במה אוכל לעזור?"


class WhatsAppAgentService:
    def __init__(
        self,
        settings: AgentSettings,
        *,
        airtable: AirtablePortalClient | None = None,
        site_api: SiteApiClient | None = None,
        alerter: OfficeEmailAlerter | None = None,
        sender: MetaWhatsAppSender | None = None,
        store: AgentStore | None = None,
        classifier: OpenAIIntentClassifier | None = None,
    ) -> None:
        self.s = settings
        self.airtable = airtable or AirtablePortalClient(settings)
        self.site_api = site_api or SiteApiClient(settings)
        self.alerter = alerter or OfficeEmailAlerter(settings)
        self.sender = sender or MetaWhatsAppSender(settings)
        self.store = store or AgentStore(settings.sqlite_db_path)
        self.classifier = classifier or OpenAIIntentClassifier(settings)
        self._sweeper_stop = threading.Event()
        self._sweeper_thread: threading.Thread | None = None

    def start_inactivity_sweeper(self) -> None:
        """מפעיל תהליכון רקע שמאפס שיחות אוטומטיות לא פעילות (לריק ב-Airtable וב-SQLite)."""
        if self._sweeper_thread and self._sweeper_thread.is_alive():
            return
        self._sweeper_stop.clear()
        interval = max(5.0, float(self.s.inactivity_sweep_interval_seconds or 60))

        def _loop() -> None:
            while not self._sweeper_stop.wait(interval):
                try:
                    self.expire_inactive_conversations()
                except Exception as e:
                    print(f"INACTIVITY SWEEPER ERROR: {type(e).__name__}: {e}", flush=True)

        self._sweeper_thread = threading.Thread(
            target=_loop, name="whatsapp-inactivity-sweeper", daemon=True
        )
        self._sweeper_thread.start()

    def stop_inactivity_sweeper(self) -> None:
        self._sweeper_stop.set()
        if self._sweeper_thread and self._sweeper_thread.is_alive():
            self._sweeper_thread.join(timeout=2.0)

    def close_conversation(
        self,
        phone: str,
        *,
        customer_record_id: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """סיום שיחה יזום: איפוס `סטטוס שיחה` ב-Airtable לריק והחזרת השיחה למצב idle."""
        norm = normalize_israeli_phone(phone)
        phone_key = norm.local or str(phone).strip()
        convo = self.store.get_conversation(phone_key)
        rec_id = (customer_record_id or (convo or {}).get("customer_record_id") or "").strip()

        if not rec_id and getattr(self.airtable, "configured", False):
            status, cust = self.airtable.find_customer_by_phone(phone_key)
            if status == "matched" and cust is not None:
                rec_id = cust.record_id

        airtable_res: dict[str, Any] | None = None
        if rec_id:
            airtable_res = self.airtable.set_customer_conversation_status(
                customer_record_id=rec_id, status=None, dry_run=dry_run
            )

        updated = self.store.mark_conversation_idle(phone_key)
        return {
            "ok": True,
            "phone": phone_key,
            "customerRecordId": rec_id or None,
            "conversation": updated,
            "airtableSync": airtable_res,
        }

    def expire_inactive_conversations(
        self,
        *,
        now_ts: float | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """בדיקת שיחות אוטומטיות שעברו את זמן חוסר הפעילות ואיפוס `סטטוס שיחה` שלהן לריק."""
        timeout_sec = max(60.0, float(self.s.conversation_inactivity_timeout_minutes or 60) * 60.0)
        candidates = self.store.list_expired_auto_conversations(timeout_sec, now_ts=now_ts)
        expired: list[dict[str, Any]] = []
        skipped_human: list[str] = []

        for convo in candidates:
            phone_key = convo["phone"]
            rec_id = (convo.get("customer_record_id") or "").strip()
            if not rec_id and getattr(self.airtable, "configured", False):
                status, cust = self.airtable.find_customer_by_phone(phone_key)
                if status == "matched" and cust is not None:
                    rec_id = cust.record_id

            airtable_res: dict[str, Any] | None = None
            if rec_id and getattr(self.airtable, "configured", False):
                current_status = self.airtable.get_customer_chat_status(rec_id)
                if current_status is None:
                    # שגיאת תקשורת מול Airtable — מדלגים למחזור הבא כדי לא לדרוס סטטוס 'נציג'
                    continue
                if current_status and current_status != "אוטומטי":
                    # נציג השתלט על השיחה ב-Airtable — לא מאפסים!
                    self.store.upsert_conversation(
                        phone_key,
                        customer_record_id=rec_id,
                        mode="human",
                        session_status="human",
                        touch_timestamp=False,
                    )
                    skipped_human.append(phone_key)
                    continue
                if current_status == "אוטומטי":
                    airtable_res = self.airtable.set_customer_conversation_status(
                        customer_record_id=rec_id, status=None, dry_run=dry_run
                    )

            self.store.mark_conversation_idle(phone_key)
            expired.append(
                {
                    "phone": phone_key,
                    "customerRecordId": rec_id or None,
                    "airtableSync": airtable_res,
                }
            )

        return {
            "ok": True,
            "timeoutMinutes": self.s.conversation_inactivity_timeout_minutes,
            "expiredCount": len(expired),
            "expired": expired,
            "skippedHuman": skipped_human,
        }

    def handle_incoming(
        self,
        *,
        from_phone: str,
        text: str,
        message_type: str = "text",
        image_url: str | None = None,
        is_delivery_note_template_reply: bool = False,
        context_order_record_id: str | None = None,
        dry_run: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        norm = normalize_israeli_phone(from_phone)
        phone_key = norm.local or str(from_phone).strip()
        raw_text = str(text or "").strip()[:2000]
        msg_type = str(message_type or "text").strip().lower()
        clean_image_url = str(image_url or "").strip() or None
        actions: list[dict[str, Any]] = []
        media: list[dict[str, Any]] = []

        # 0. רשימת התעלמות מוחלטת — אפס תגובה ואפס גישה ל-DB
        if is_ignored_phone(from_phone, self.s.extra_ignored_phones):
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": "ignored_phone",
                    "intent": "ignored_phone",
                    "sendReply": False,
                    "reply": None,
                    "media": [],
                    "actions": [],
                }
            )

        # 1. לחיצות כפתורי תבנית — Make כבר מעדכן Airtable, אסור להפריע
        if msg_type in {"button", "interactive"}:
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": "template_button_handled_by_make",
                    "intent": "template_button_passthrough",
                    "sendReply": False,
                    "reply": None,
                    "media": [],
                    "actions": [],
                }
            )

        # 1.1 ריאקציות (👍) ומדבקות ללא טקסט — מתעלמים בשקט כדי לא להעיר את הבוט
        if msg_type in {"reaction", "sticker"} and not raw_text:
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": f"ignored_{msg_type}",
                    "intent": f"ignored_{msg_type}",
                    "sendReply": False,
                    "reply": None,
                    "media": [],
                    "actions": [],
                }
            )

        # 1.2 הודעה ריקה לגמרי (ללא טקסט, ללא תמונה ולא קולית)
        if not raw_text and not clean_image_url and msg_type != "audio":
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": "empty_message",
                    "intent": "empty_message",
                    "sendReply": False,
                    "reply": None,
                    "media": [],
                    "actions": [],
                }
            )

        # 2. תשובת נציג מ.ס.ש (1-על-1) -> העברת עדכון חזרה ללקוח
        if self.s.whatsapp_mss_rep_phone and phones_match(
            from_phone, self.s.whatsapp_mss_rep_phone
        ):
            m = re.search(r"\b(M\d{4,})\b", raw_text, flags=re.IGNORECASE)
            ticket = self.store.resolve_open_mss_ticket(m.group(1) if m else None)
            if not ticket:
                return self._normalize_response_fields(
                    {
                        "ok": True,
                        "ignored": False,
                        "reason": "no_open_mss_ticket",
                        "intent": "mss_rep_reply",
                        "sendReply": True,
                        "reply": "לא נמצאה פנייה פתוחה להעברה. אנא ציין מספר פנייה (לדוגמה M0001).",
                        "media": [],
                        "actions": [],
                    }
                )
            clean_customer_msg = sanitize_outbound_reply(
                f"עדכון לגבי הגעת הנהג להיום ({ticket['order_numbers']}):\n{raw_text}"
            )
            self.store.close_mss_ticket(ticket["ticket_id"])
            self.store.log_message(
                phone=ticket["customer_phone"],
                direction="out",
                sender="mss",
                text=clean_customer_msg,
                intent="mss_rep_reply",
            )
            relay_res = self.sender.send_text(
                normalize_israeli_phone(ticket["customer_phone"]).canonical,
                clean_customer_msg,
                dry_run=dry_run,
            )
            actions.append(
                {
                    "type": "relay_mss_reply_to_customer",
                    "target": ticket["customer_phone"],
                    "ticketId": ticket["ticket_id"],
                    "executed": bool(relay_res.get("ok")),
                    "text": clean_customer_msg,
                }
            )
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": False,
                    "intent": "mss_rep_reply",
                    "sendReply": True,
                    "reply": f"העדכון התקבל והועבר ללקוח {ticket['customer_name']} ({ticket['ticket_id']}).",
                    "media": [],
                    "actions": actions,
                }
            )

        # 3. בדיקת מצב השיחה — Airtable משמש כמקור האמת (ואם לא מוגדר/לא נמצא לקוח, משתמשים ב-SQLite המקומי)
        existing_convo = self.store.get_conversation(phone_key)
        auth_status: str = "unconfigured"
        auth_cust: Any = None
        if getattr(self.airtable, "configured", False):
            auth_status, auth_cust = self._authenticate_portal(phone_key, touch_timestamp=False)

        airtable_chat_status = ""
        if auth_status == "matched" and auth_cust is not None:
            airtable_chat_status = str(getattr(auth_cust, "chat_status", "") or "").strip()
            # כל ערך שאינו ריק ואינו 'אוטומטי' (למשל 'נציג') חוסם מענה של הבוט
            if airtable_chat_status and airtable_chat_status != "אוטומטי":
                self.store.upsert_conversation(
                    phone_key,
                    customer_name=auth_cust.company_name,
                    customer_number=auth_cust.customer_number,
                    customer_record_id=auth_cust.record_id,
                    mode="human",
                    session_status="human",
                    now_ts=now_ts,
                )
                self.store.log_message(
                    phone=phone_key, direction="in", sender="customer", text=raw_text, intent="human_mode"
                )
                return self._normalize_response_fields(
                    {
                        "ok": True,
                        "ignored": True,
                        "reason": "human_takeover_airtable",
                        "intent": "human_takeover",
                        "sendReply": False,
                        "reply": None,
                        "media": [],
                        "actions": [],
                    }
                )
        elif existing_convo and existing_convo.get("mode") == "human":
            # גיבוי למתג המקומי של הפורטל כאשר Airtable לא זמין או שהטלפון לא מזוהה ב-Airtable
            self.store.upsert_conversation(
                phone_key, mode="human", session_status="human", now_ts=now_ts
            )
            self.store.log_message(
                phone=phone_key, direction="in", sender="customer", text=raw_text, intent="human_mode"
            )
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": "human_takeover_portal",
                    "intent": "human_takeover",
                    "sendReply": False,
                    "reply": None,
                    "media": [],
                    "actions": [],
                }
            )

        # 3.0 הודעה קולית שהגיעה ללא תמלול טקסט — תשובה מנומסת בלי לפנות לאתר עם טקסט ריק
        if msg_type == "audio" and not raw_text:
            audio_reply = "היי, כרגע לא הצלחתי לפענח את ההודעה הקולית — אפשר לכתוב לי בקצרה במה אוכל לעזור?"
            self.store.log_message(
                phone=phone_key, direction="in", sender="customer", text="[הודעה קולית ללא תמלול]", intent="audio_untranscribed"
            )
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=audio_reply, intent="audio_untranscribed"
            )
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": False,
                    "reason": "audio_untranscribed",
                    "intent": "audio_untranscribed",
                    "sendReply": True,
                    "reply": audio_reply,
                    "media": [],
                    "actions": [],
                }
            )

        # 3.1 זיהוי פתיחת שיחה חדשה (ברירת מחדל ריק ב-Airtable או לאחר חוסר פעילות)
        now = float(now_ts) if now_ts is not None else time.time()
        timeout_sec = max(60.0, float(self.s.conversation_inactivity_timeout_minutes or 60) * 60.0)
        local_expired = bool(
            existing_convo
            and (now - float(existing_convo.get("last_message_at") or 0.0)) >= timeout_sec
        )
        if auth_status == "matched" and auth_cust is not None:
            is_new_session = (not airtable_chat_status) or local_expired
        else:
            is_new_session = (
                existing_convo is None
                or existing_convo.get("session_status") != "auto"
                or local_expired
            )

        # 3.2 בדיקת הקשר לתבניות אישור האספקה של Make (כן/לא -> שעות אספקה / תאריך חלופי)
        delivery_ctx: DeliveryFlowContext | None = None
        if auth_status == "matched" and auth_cust is not None:
            delivery_ctx = self._detect_delivery_flow_context(
                auth_cust.customer_number,
                has_active_agent_chat=(not is_new_session),
                context_order_record_id=context_order_record_id,
            )

        # 3.2.0 הודעת תודה/פרידה בלבד (למשל "תודה רבה", "מעולה תודה") — לא כותבים ל-הערות אספקה ולא שולחים לחיפוש באתר!
        if (
            not is_delivery_note_template_reply
            and is_pure_thanks(raw_text)
            and (delivery_ctx is None or delivery_ctx.stage != "awaiting_approval")
        ):
            thanks_reply = "בשמחה! אם תצטרך משהו נוסף אני כאן."
            self.store.log_message(
                phone=phone_key, direction="in", sender="customer", text=raw_text, intent="closing_thanks"
            )
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=thanks_reply, intent="closing_thanks"
            )
            return self._normalize_response_fields(
                {
                    "ok": True,
                    "ignored": False,
                    "intent": "closing_thanks",
                    "sessionStarted": False,
                    "sendReply": True,
                    "reply": thanks_reply,
                    "media": [],
                    "actions": [],
                }
            )

        # בשיחה חדשה לא מעבירים היסטוריה משיחה ישנה כדי שלא תבלבל את מסווג הכוונות
        recent_messages = [] if is_new_session else self.store.get_messages(phone_key, limit=4)
        classification = self.classifier.classify(
            raw_text,
            message_type=msg_type,
            is_delivery_note_template_reply=is_delivery_note_template_reply,
            recent_messages=recent_messages,
            delivery_context=delivery_ctx,
        )
        intent = classification.intent

        # 3.2.1 תגובה במלל חופשי לתבנית האספקה (כן/לא / שעות / תאריך חלופי) — לא פותחים שיחת מיה!
        if intent in DELIVERY_FLOW_INTENTS and delivery_ctx is not None and auth_cust is not None:
            self.store.log_message(
                phone=phone_key, direction="in", sender="customer", text=raw_text, intent=intent
            )
            res = self._handle_delivery_flow_intent(
                phone_key=phone_key,
                cust=auth_cust,
                raw_text=raw_text,
                intent=intent,
                delivery_ctx=delivery_ctx,
                dry_run=dry_run,
            )
            return self._with_classification_meta(res, classification)

        # בפתיחת שיחה רגילה מסמנים את `סטטוס שיחה` של הלקוח ב-Airtable כ-"אוטומטי"
        # (אם זו פנייה שמעבירה מיד לנציג, הטיפול עצמו יסמן ישירות "נציג" בלי PATCH כפול)
        will_escalate_immediately = intent in {
            "human_agent_request",
            "issue_or_credit",
            "allocation_number",
        }
        if (
            auth_status == "matched"
            and auth_cust is not None
            and airtable_chat_status != "אוטומטי"
            and not will_escalate_immediately
        ):
            status_upd = self.airtable.set_customer_conversation_status(
                customer_record_id=auth_cust.record_id,
                status="אוטומטי",
                dry_run=dry_run,
            )
            actions.append({"type": "set_airtable_customer_chat_status", **status_upd})

        # רישום הודעה נכנסת ורענון טיימר פעילות השיחה ביומן הפורטל
        self.store.upsert_conversation(
            phone_key,
            customer_name=auth_cust.company_name if auth_status == "matched" and auth_cust else None,
            customer_number=auth_cust.customer_number if auth_status == "matched" and auth_cust else None,
            customer_record_id=auth_cust.record_id if auth_status == "matched" and auth_cust else None,
            mode="auto",
            session_status="auto",
            now_ts=now,
        )
        self.store.log_message(
            phone=phone_key, direction="in", sender="customer", text=raw_text, intent=intent
        )

        # 3.3 ברכה בלבד ("היי", "שלום", "בוקר טוב") -> תשובת פתיחה של מיה ללא הפניה מיותרת
        if intent == "greeting":
            greeting_reply = WELCOME_GREETING_MESSAGE if is_new_session else ACTIVE_GREETING_REPLY
            greeting_reply = sanitize_outbound_reply(greeting_reply)
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=greeting_reply, intent=intent
            )
            return self._with_classification_meta(
                {
                    "ok": True,
                    "ignored": False,
                    "intent": intent,
                    "sessionStarted": is_new_session,
                    "sendReply": True,
                    "reply": greeting_reply,
                    "media": [],
                    "actions": actions,
                },
                classification,
            )

        reply_prefix = f"{WELCOME_INTRO_PREFIX}\n" if is_new_session else ""

        # 4. שאלות פורטל Airtable + תגובה חופשית להערות אספקה
        if intent in {
            "driver_eta",
            "delivery_date",
            "past_deliveries",
            "pallets_count",
            "delivery_address",
            "delivery_note_reply",
        }:
            res = self._handle_portal_intent(
                phone_key=phone_key,
                raw_text=raw_text,
                intent=intent,
                context_order_record_id=context_order_record_id,
                asks_tomorrow=classification.asks_tomorrow,
                dry_run=dry_run,
                auth_override=(auth_status, auth_cust),
                reply_prefix=reply_prefix,
            )
            res["actions"] = actions + list(res.get("actions") or [])
            res["sessionStarted"] = is_new_session
            return self._with_classification_meta(res, classification)

        # 5. בקשה לנציג אנושי / חוסרים / עודפים / זיכויים / הנחות / הקצאה -> מייל למשרד + העברה לנציג
        if intent in {"human_agent_request", "issue_or_credit", "allocation_number"}:
            res = self._handle_office_alert_intent(
                phone_key=phone_key,
                raw_text=raw_text,
                intent=intent,
                dry_run=dry_run,
                auth_override=(auth_status, auth_cust),
                reply_prefix=reply_prefix,
            )
            res["actions"] = actions + list(res.get("actions") or [])
            res["sessionStarted"] = is_new_session
            return self._with_classification_meta(res, classification)

        # 6. שאלות אתר / מלאי / צפי / מחירים / הזמנות / חשבוניות -> העברה מאובטחת ל-adar26.co.il (כולל הסיווג)
        site_res = self.site_api.ask(
            from_phone=phone_key,
            text=raw_text,
            intent=intent,
            message_type=message_type,
            image_url=image_url,
            dry_run=dry_run,
        )
        raw_site_reply = str(site_res.get("reply") or "").strip()
        if raw_site_reply:
            combined_reply = (
                raw_site_reply
                if (not reply_prefix or raw_site_reply.startswith(WELCOME_INTRO_PREFIX))
                else f"{reply_prefix}{raw_site_reply}"
            )
        elif is_new_session:
            combined_reply = WELCOME_GREETING_MESSAGE
        else:
            combined_reply = ""

        reply = sanitize_outbound_reply(combined_reply)
        media = list(site_res.get("media") or [])
        actions.extend(site_res.get("actions") or [])
        if reply:
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=reply, intent=intent
            )
        site_payload: dict[str, Any] = {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sessionStarted": is_new_session,
            "sendReply": bool(reply),
            "reply": reply or None,
            "media": media,
            "actions": actions,
        }
        if not site_res.get("ok") and site_res.get("reason"):
            site_payload["siteApiReason"] = site_res.get("reason")
        return self._with_classification_meta(
            site_payload,
            classification,
        )

    @staticmethod
    def _normalize_response_fields(res: dict[str, Any]) -> dict[str, Any]:
        """מבטיח שכל תשובה ל-Make תמיד מכילה את אותם שדות עליונים קבועים."""
        out = dict(res)
        email_action = next(
            (
                a
                for a in (out.get("actions") or [])
                if isinstance(a, dict) and a.get("type") == "send_office_email"
            ),
            None,
        )
        if email_action:
            sent_by_server = bool(email_action.get("sentByServer") or email_action.get("executed"))
            is_dry = bool(email_action.get("dryRun"))
            out["sendEmailAlert"] = (not is_dry) and (not sent_by_server)
            out["emailAlert"] = {
                "to": email_action.get("to") or "",
                "subject": email_action.get("subject") or "",
                "html": email_action.get("html") or "",
                "text": email_action.get("text") or "",
                "badge": email_action.get("badge") or "",
                "title": email_action.get("title") or "",
                "customerName": email_action.get("customerName") or "",
                "customerNumber": email_action.get("customerNumber") or "",
                "phone": email_action.get("phone") or "",
                "details": email_action.get("details") or "",
                "sentByServer": sent_by_server,
            }
        else:
            out.setdefault("sendEmailAlert", False)
            out.setdefault("emailAlert", None)

        out["escalatedToHuman"] = bool(out.get("escalatedToHuman")) or any(
            isinstance(a, dict)
            and a.get("type") == "set_airtable_customer_chat_status"
            and (a.get("status") == "נציג" or a.get("preview") == "נציג")
            for a in (out.get("actions") or [])
        )
        out.setdefault("sessionStarted", False)
        out.setdefault("isDeliveryTemplateReply", False)
        out.setdefault("deliveryFlowAction", None)
        out.setdefault("deliveryFlowOrderRecordId", None)
        out.setdefault("deliveryFlowOrderNumber", None)
        out.setdefault("deliveryFlowValue", None)
        return out

    @classmethod
    def _with_classification_meta(
        cls, res: dict[str, Any], classification: IntentClassification
    ) -> dict[str, Any]:
        out = cls._normalize_response_fields(res)
        out["intentSource"] = classification.source
        out["intentConfidence"] = round(classification.confidence, 3)
        if classification.fallback_reason:
            out["intentFallbackReason"] = classification.fallback_reason
        return out

    def _detect_delivery_flow_context(
        self,
        customer_number: str,
        *,
        has_active_agent_chat: bool,
        context_order_record_id: str | None = None,
    ) -> DeliveryFlowContext | None:
        """מזהה לפי Airtable אם ללקוח יש הזמנה עם `בצפי = 1` שממתינה לתגובה לתבנית אספקה."""
        if not customer_number or not hasattr(self.airtable, "get_orders_for_customer"):
            return None
        try:
            all_orders = self.airtable.get_orders_for_customer(customer_number, max_records=30)
        except Exception:
            return None
        forecast_orders = [o for o in all_orders if bool(getattr(o, "in_forecast", False))]
        if not forecast_orders:
            return None

        # אם הגיע מזהה הזמנה ספציפי מ-Make — נותנים לו עדיפות
        ordered = list(forecast_orders)
        if context_order_record_id:
            ordered.sort(key=lambda o: 0 if o.record_id == context_order_record_id else 1)

        # שלב 2א: בצפי = 1, אישור אספקה = "כן" ו-הערות אספקה ריק -> ממתין לשעות אספקה
        for o in ordered:
            approval = str(getattr(o, "delivery_approval", "") or "").strip()
            notes = str(getattr(o, "delivery_notes", "") or "").strip()
            if approval == "כן" and not notes:
                print(
                    "DELIVERY FLOW CONTEXT:",
                    f"customer={customer_number}",
                    f"order={o.order_number}",
                    "stage=awaiting_hours",
                    flush=True,
                )
                return DeliveryFlowContext(
                    stage="awaiting_hours",
                    order_record_id=o.record_id,
                    order_number=o.order_number or "—",
                    delivery_date_he=format_iso_date_he(o.delivery_date),
                    has_active_agent_chat=has_active_agent_chat,
                )

        # שלב 2ב: בצפי = 1, אישור אספקה = "לא" ו-הערות אספקה ריק -> ממתין לתאריך חלופי
        for o in ordered:
            approval = str(getattr(o, "delivery_approval", "") or "").strip()
            notes = str(getattr(o, "delivery_notes", "") or "").strip()
            if approval == "לא" and not notes:
                print(
                    "DELIVERY FLOW CONTEXT:",
                    f"customer={customer_number}",
                    f"order={o.order_number}",
                    "stage=awaiting_new_date",
                    flush=True,
                )
                return DeliveryFlowContext(
                    stage="awaiting_new_date",
                    order_record_id=o.record_id,
                    order_number=o.order_number or "—",
                    delivery_date_he=format_iso_date_he(o.delivery_date),
                    has_active_agent_chat=has_active_agent_chat,
                )

        # שלב 1: בצפי = 1 ו-אישור אספקה ריק -> ממתין לאישור כן/לא
        for o in ordered:
            approval = str(getattr(o, "delivery_approval", "") or "").strip()
            if not approval:
                print(
                    "DELIVERY FLOW CONTEXT:",
                    f"customer={customer_number}",
                    f"order={o.order_number}",
                    "stage=awaiting_approval",
                    flush=True,
                )
                return DeliveryFlowContext(
                    stage="awaiting_approval",
                    order_record_id=o.record_id,
                    order_number=o.order_number or "—",
                    delivery_date_he=format_iso_date_he(o.delivery_date),
                    has_active_agent_chat=has_active_agent_chat,
                )

        # שלב 3: בצפי = 1, כבר אושר/נדחה וכבר הוזנה הערה -> מאפשר הוספת הערה נוספת לנהג (למשל "יתקשר חצי שעה מראש")
        for o in ordered:
            approval = str(getattr(o, "delivery_approval", "") or "").strip()
            notes = str(getattr(o, "delivery_notes", "") or "").strip()
            if approval in {"כן", "לא"} and notes:
                print(
                    "DELIVERY FLOW CONTEXT:",
                    f"customer={customer_number}",
                    f"order={o.order_number}",
                    "stage=additional_note",
                    flush=True,
                )
                return DeliveryFlowContext(
                    stage="additional_note",
                    order_record_id=o.record_id,
                    order_number=o.order_number or "—",
                    delivery_date_he=format_iso_date_he(o.delivery_date),
                    has_active_agent_chat=has_active_agent_chat,
                )
        return None

    def _handle_delivery_flow_intent(
        self,
        *,
        phone_key: str,
        cust: Any,
        raw_text: str,
        intent: str,
        delivery_ctx: DeliveryFlowContext,
        dry_run: bool,
    ) -> dict[str, Any]:
        """טיפול בתגובה במלל חופשי לתבנית האספקה — ללא פתיחת שיחת מיה ועם שדות מוכנים ל-Make."""
        actions: list[dict[str, Any]] = []
        reply: str | None = None
        flow_action: str
        flow_value: str

        if intent == "delivery_approval_yes":
            flow_action = "approval_yes"
            flow_value = "כן"
            # Make ממשיך את מסלול הכפתור 'כן' (מעדכן Airtable ושולח את תבנית השעות)
            reply = None
        elif intent == "delivery_approval_no":
            flow_action = "approval_no"
            flow_value = raw_text
            # Make ממשיך את מסלול הכפתור 'לא' (מעדכן Airtable ושולח "לאיזה תאריך תרצה?")
            reply = None
        elif intent == "delivery_extra_note" or (
            intent == "delivery_hours_reply" and delivery_ctx.stage == "additional_note"
        ):
            flow_action = "additional_note"
            flow_value = raw_text
            if self.s.enable_airtable_note_write:
                upd = self.airtable.update_delivery_note_only(
                    record_id=delivery_ctx.order_record_id,
                    customer_number=cust.customer_number,
                    new_note_text=raw_text,
                    dry_run=dry_run,
                )
                actions.append({"type": "update_airtable_delivery_note", **upd})
            reply = "תודה! הערת האספקה הנוספת שלך עודכנה במערכת."
        elif intent == "delivery_hours_reply":
            flow_action = "delivery_hours"
            flow_value = raw_text
            if self.s.enable_airtable_note_write:
                upd = self.airtable.update_delivery_note_only(
                    record_id=delivery_ctx.order_record_id,
                    customer_number=cust.customer_number,
                    new_note_text=raw_text,
                    dry_run=dry_run,
                )
                actions.append({"type": "update_airtable_delivery_note", **upd})
            reply = "תודה! שעות האספקה שציינת נקלטו ועודכנו במערכת."
        else:  # delivery_reschedule_reply
            flow_action = "reschedule_date"
            flow_value = raw_text
            if self.s.enable_airtable_note_write:
                upd = self.airtable.update_delivery_note_only(
                    record_id=delivery_ctx.order_record_id,
                    customer_number=cust.customer_number,
                    new_note_text=f"תאריך אספקה מבוקש: {raw_text}",
                    dry_run=dry_run,
                )
                actions.append({"type": "update_airtable_delivery_note", **upd})
            reply = "תודה! בקשת שינוי תאריך האספקה שלך נקלטה ותטופל בהקדם."

        clean_reply = sanitize_outbound_reply(reply) if reply else ""
        if clean_reply:
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=clean_reply, intent=intent
            )

        return {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sessionStarted": False,
            "isDeliveryTemplateReply": True,
            "deliveryFlowAction": flow_action,
            "deliveryFlowOrderRecordId": delivery_ctx.order_record_id,
            "deliveryFlowOrderNumber": delivery_ctx.order_number,
            "deliveryFlowValue": flow_value,
            "sendReply": bool(clean_reply),
            "reply": clean_reply or None,
            "media": [],
            "actions": actions,
        }

    def _escalate_to_human(
        self,
        *,
        phone_key: str,
        cust: Any,
        dry_run: bool,
    ) -> dict[str, Any]:
        """מעביר שיחה לטיפול נציג: מעדכן `סטטוס שיחה = נציג` ב-Airtable ונועל ב-SQLite."""
        upd = self.airtable.set_customer_conversation_status(
            customer_record_id=cust.record_id,
            status="נציג",
            dry_run=dry_run,
        )
        if not dry_run:
            self.store.upsert_conversation(
                phone_key,
                customer_name=cust.company_name,
                customer_number=cust.customer_number,
                customer_record_id=cust.record_id,
                mode="human",
                session_status="human",
            )
        return {"type": "set_airtable_customer_chat_status", **upd}

    def _authenticate_portal(
        self, phone_key: str, *, touch_timestamp: bool = True
    ) -> tuple[str, Any]:
        try:
            status, data = self.airtable.find_customer_by_phone(phone_key)
        except Exception as e:
            print(f"AIRTABLE AUTH ERROR ({type(e).__name__}): {e}", flush=True)
            return ("error", None)
        if status == "matched" and data is not None:
            self.store.upsert_conversation(
                phone_key,
                customer_name=data.company_name,
                customer_number=data.customer_number,
                customer_record_id=data.record_id,
                touch_timestamp=touch_timestamp,
            )
        return status, data

    def _unverified_reply(self, status: str) -> str:
        if status == "error":
            return "יש כרגע עומס רגעי במערכת — נא לנסות שוב בעוד רגע."
        if status == "ambiguous":
            return "זיהינו את מספר הטלפון בכמה כרטיסי לקוח. אנא ציין את שם החנות/הסניף ומספר הלקוח."
        return "לא הצלחנו לאמת את מספר הטלפון במערכת. מטעמי פרטיות אנא פנה מהמספר שרשום בכרטיס הלקוח או פנה למשרד."

    def _handle_portal_intent(
        self,
        *,
        phone_key: str,
        raw_text: str,
        intent: str,
        context_order_record_id: str | None,
        asks_tomorrow: bool = False,
        dry_run: bool,
        auth_override: tuple[str, Any] | None = None,
        reply_prefix: str = "",
    ) -> dict[str, Any]:
        if auth_override is not None:
            status, cust = auth_override
        else:
            status, cust = self._authenticate_portal(phone_key)
        if status != "matched" or cust is None:
            reply = sanitize_outbound_reply(f"{reply_prefix}{self._unverified_reply(status)}")
            self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
            return {
                "ok": True,
                "ignored": False,
                "intent": intent,
                "sendReply": True,
                "reply": reply,
                "media": [],
                "actions": [],
            }

        # כיבוד שדה `סטטוס שיחה = נציג` מתוך Airtable (גיבוי לקריאות ישירות)
        if auth_override is None and self.airtable.is_human_takeover_active(cust.record_id):
            self.store.upsert_conversation(phone_key, mode="human", session_status="human")
            return {
                "ok": True,
                "ignored": True,
                "reason": "human_takeover_airtable",
                "intent": intent,
                "sendReply": False,
                "reply": None,
                "media": [],
                "actions": [],
            }

        actions: list[dict[str, Any]] = []
        cust_num = cust.customer_number

        try:
            if intent == "delivery_note_reply":
                orders = self.airtable.get_orders_for_customer(cust_num, max_records=10)
                target_id = context_order_record_id or (orders[0].record_id if orders else "")
                if not target_id:
                    reply = "תודה על התגובה — לא נמצאה הזמנה פעילה לעדכון, העברנו למשרד."
                else:
                    upd = self.airtable.update_delivery_note_only(
                        record_id=target_id,
                        customer_number=cust_num,
                        new_note_text=raw_text,
                        dry_run=dry_run,
                    )
                    actions.append({"type": "update_airtable_delivery_note", **upd})
                    reply = (
                        "תודה! הערת האספקה שלך עודכנה במערכת."
                        if upd.get("ok")
                        else "תודה! הערת האספקה נקלטה ותטופל על ידי המשרד."
                    )

            elif intent == "driver_eta":
                has_today, today_iso, today_orders = self.airtable.get_delivery_today(cust_num)
                if has_today:
                    order_nums = [o.order_number for o in today_orders if o.order_number]
                    ticket_id = self.store.create_mss_ticket(
                        customer_phone=phone_key,
                        customer_name=cust.company_name,
                        customer_number=cust_num,
                        order_numbers=order_nums,
                    )
                    if self.s.whatsapp_mss_rep_phone:
                        msg_to_mss = (
                            f"[{ticket_id}] שלום מ.ס.ש, הלקוח {cust.company_name} (מס׳ {cust_num}) "
                            f"שואל מתי הנהג מגיע היום עבור הזמנה {', '.join(order_nums)}. "
                            f"השב עם {ticket_id} וזמן הגעה."
                        )
                        send_res = self.sender.send_text(
                            normalize_israeli_phone(self.s.whatsapp_mss_rep_phone).canonical,
                            msg_to_mss,
                            dry_run=dry_run,
                        )
                        actions.append(
                            {
                                "type": "send_mss_inquiry",
                                "ticketId": ticket_id,
                                "target": self.s.whatsapp_mss_rep_phone,
                                "executed": bool(send_res.get("ok")),
                                "text": msg_to_mss,
                            }
                        )
                    else:
                        alert = self.alerter.send_alert(
                            subject=f"בירור הגעת נהג (מ.ס.ש) — {cust.company_name}",
                            badge="סוכן וואטסאפ · מ.ס.ש",
                            title="ללקוח יש הזמנה להיום — נא לברר מול מ.ס.ש מתי הנהג מגיע",
                            customer_name=cust.company_name,
                            customer_number=cust_num,
                            phone=phone_key,
                            details=raw_text,
                            extra_rows=[
                                ("תאריך אספקה", today_iso),
                                ("הזמנות להיום", ", ".join(order_nums) or "—"),
                                ("מספר פנייה", ticket_id),
                            ],
                            dry_run=dry_run,
                        )
                        actions.append({"type": "send_office_email", **alert})
                        actions.append(
                            self._escalate_to_human(phone_key=phone_key, cust=cust, dry_run=dry_run)
                        )
                    reply = (
                        f"אישרנו שיש לך הזמנה מתוכננת להיום ({', '.join(order_nums)}). "
                        "פנינו לבירור מועד הגעת הנהג ונעדכן אותך מיד כשנקבל תשובה."
                    )
                else:
                    alert = self.alerter.send_alert(
                        subject=f"פנייה על נהג ללא הזמנה להיום ({today_iso}) — {cust.company_name}",
                        badge="סוכן וואטסאפ · מיקום נהג",
                        title="לקוח שואל איפה הנהג / לא קיבל סחורה — אין הזמנה להיום בפורטל",
                        customer_name=cust.company_name,
                        customer_number=cust_num,
                        phone=phone_key,
                        details=raw_text,
                        extra_rows=[("תאריך שנבדק", today_iso)],
                        dry_run=dry_run,
                    )
                    actions.append({"type": "send_office_email", **alert})
                    actions.append(
                        self._escalate_to_human(phone_key=phone_key, cust=cust, dry_run=dry_run)
                    )
                    reply = "לא מופיעה לנו הזמנה מתוכננת להיום עבורך. העברנו התראה למשרד והם יחזרו אליך בהקדם."

            elif intent == "delivery_date":
                today = today_israel_iso()
                open_orders = [
                    o
                    for o in self.airtable.get_open_delivery_orders(cust_num)
                    if not is_past_delivery_date(o.delivery_date, today)
                ]
                if not open_orders:
                    reply = "אין כרגע הזמנות פתוחות שממתינות לאספקה (לא כולל הזמנות שכבר הועמסו, נשלחו או שתאריך האספקה שלהן עבר)."
                else:
                    lines = [
                        f"• הזמנה {o.order_number or '—'}: תאריך אספקה {format_iso_date_he(o.delivery_date)}"
                        for o in open_orders[:5]
                    ]
                    reply = "מועדי האספקה להזמנות הפתוחות שלך:\n" + "\n".join(lines)

            elif intent == "past_deliveries":
                shipped_orders = self.airtable.get_shipped_delivery_orders(cust_num)
                if not shipped_orders:
                    reply = "לא נמצאו הזמנות קודמות שכבר נשלחו או הועמסו עבורך במערכת."
                else:
                    lines = [
                        f"• הזמנה {o.order_number or '—'}: {format_iso_date_he(o.delivery_date)}"
                        for o in shipped_orders[:5]
                    ]
                    reply = "הזמנות אחרונות שנשלחו עבורך:\n" + "\n".join(lines)

            elif intent == "pallets_count":
                orders = self.airtable.get_orders_for_customer(cust_num, max_records=30)
                asks_tomorrow_eff = asks_tomorrow or ("מחר" in raw_text)
                today = today_israel_iso()
                tmr = tomorrow_israel_iso()
                upcoming_orders = [
                    o
                    for o in orders
                    if not is_past_delivery_date(o.delivery_date, today)
                    and not (
                        not o.delivery_date
                        and o.status
                        and o.status in EXCLUDED_OPEN_DELIVERY_STATUSES
                    )
                ]
                upcoming_orders.sort(key=lambda o: o.delivery_date or "9999-12-31")
                selected = (
                    [o for o in upcoming_orders if o.delivery_date == tmr]
                    if asks_tomorrow_eff
                    else upcoming_orders[:5]
                )
                if not selected:
                    reply = (
                        f"לא מופיעה כרגע הזמנה לאספקה מחר ({format_iso_date_he(tmr)})."
                        if asks_tomorrow_eff
                        else "לא נמצאו כרגע הזמנות פעילות להיום או לימים הקרובים עבורך."
                    )
                else:
                    lines = []
                    for o in selected:
                        date_suffix = (
                            f" ({format_iso_date_he(o.delivery_date)})" if o.delivery_date else ""
                        )
                        if o.pallets_count is None:
                            lines.append(
                                f"• הזמנה {o.order_number or '—'}{date_suffix}: עדיין בהכנה — טרם הוזנה כמות משטחים סופית."
                            )
                        else:
                            lines.append(
                                f"• הזמנה {o.order_number or '—'}{date_suffix}: {o.pallets_count} משטחים"
                            )
                    reply = "\n".join(lines)

            else:  # delivery_address
                orders = self.airtable.get_orders_for_customer(cust_num, max_records=30)
                today = today_israel_iso()
                upcoming_orders = [
                    o
                    for o in orders
                    if not is_past_delivery_date(o.delivery_date, today)
                    and not (
                        not o.delivery_date
                        and o.status
                        and o.status in EXCLUDED_OPEN_DELIVERY_STATUSES
                    )
                ]
                upcoming_orders.sort(key=lambda o: o.delivery_date or "9999-12-31")
                if not upcoming_orders:
                    reply = "לא נמצאה כרגע הזמנה פעילה להיום או לימים הקרובים בפורטל עבורך."
                else:
                    target = upcoming_orders[0]
                    addr = ", ".join(p for p in (target.address, target.city) if p)
                    reply = (
                        f"כתובת המשלוח להזמנה {target.order_number or '—'}: {addr}"
                        if addr
                        else f"לא הוזנה כתובת משלוח להזמנה {target.order_number or '—'}."
                    )
        except Exception as e:
            print(f"AIRTABLE PORTAL INTENT ERROR ({intent}, {type(e).__name__}): {e}", flush=True)
            reply = "לא ניתן היה לשלוף כרגע את נתוני ההזמנות — נא לנסות שוב בעוד רגע."

        reply = sanitize_outbound_reply(f"{reply_prefix}{reply}")
        self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
        return {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sendReply": True,
            "reply": reply,
            "media": [],
            "actions": actions,
            "airtableFieldsRead": list(ALLOWED_AIRTABLE_ORDER_READ_FIELDS),
        }

    def _handle_office_alert_intent(
        self,
        *,
        phone_key: str,
        raw_text: str,
        intent: str,
        dry_run: bool,
        auth_override: tuple[str, Any] | None = None,
        reply_prefix: str = "",
    ) -> dict[str, Any]:
        if auth_override is not None:
            status, cust = auth_override
        else:
            status, cust = self._authenticate_portal(phone_key)
        if status != "matched" or cust is None:
            if intent == "human_agent_request":
                alert_title = f"הלקוח: לא מזוהה ({phone_key}) מבקש שיחה עם נציג"
                alert = self.alerter.send_alert(
                    subject=alert_title,
                    badge="סוכן וואטסאפ · בקשה לנציג",
                    title=alert_title,
                    customer_name="לא מזוהה",
                    customer_number="",
                    phone=phone_key,
                    details=raw_text,
                    dry_run=dry_run,
                )
                if not dry_run:
                    self.store.upsert_conversation(phone_key, mode="human", session_status="human")
                reply = sanitize_outbound_reply(
                    f"{reply_prefix}כמובן! העברתי את הבקשה שלך למשרד, נציג יחזור אליך בהקדם."
                )
                self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
                return {
                    "ok": True,
                    "ignored": False,
                    "intent": intent,
                    "escalatedToHuman": True,
                    "sendReply": True,
                    "reply": reply,
                    "media": [],
                    "actions": [{"type": "send_office_email", **alert}],
                }
            reply = sanitize_outbound_reply(f"{reply_prefix}{self._unverified_reply(status)}")
            self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
            return {
                "ok": True,
                "ignored": False,
                "intent": intent,
                "sendReply": True,
                "reply": reply,
                "media": [],
                "actions": [],
            }

        if intent == "human_agent_request":
            customer_label = cust.company_name or "לא מזוהה"
            alert_title = f"הלקוח: {customer_label} מבקש שיחה עם נציג"
            alert = self.alerter.send_alert(
                subject=alert_title,
                badge="סוכן וואטסאפ · בקשה לנציג",
                title=alert_title,
                customer_name=cust.company_name,
                customer_number=cust.customer_number,
                phone=phone_key,
                details=raw_text,
                dry_run=dry_run,
            )
            reply = "כמובן! העברתי את הבקשה שלך למשרד, נציג יחזור אליך בהקדם."
        elif intent == "allocation_number":
            alert = self.alerter.send_alert(
                subject=f"בקשה למספר הקצאה לחשבונית (וואטסאפ) — {cust.company_name}",
                badge="סוכן וואטסאפ · מספר הקצאה",
                title="לקוח מבקש מספר הקצאה לחשבונית",
                customer_name=cust.company_name,
                customer_number=cust.customer_number,
                phone=phone_key,
                details=raw_text,
                extra_rows=[("סטטוס חיפוש", "לא אותר מספר הקצאה זמין")],
                dry_run=dry_run,
            )
            reply = "מספר ההקצאה לא זמין עדיין לשליפה אוטומטית. שלחנו בקשה למשרד והם יחזרו אליך בהקדם."
        else:
            alert = self.alerter.send_alert(
                subject=f"בקשת זיכוי / דיווח חוסר או הנחה (וואטסאפ) — {cust.company_name}",
                badge="סוכן וואטסאפ · זיכוי / חוסר / הנחה",
                title="לקוח ביקש זיכוי, הנחה או דיווח על חוסר/עודף",
                customer_name=cust.company_name,
                customer_number=cust.customer_number,
                phone=phone_key,
                details=raw_text,
                dry_run=dry_run,
            )
            reply = "קיבלנו את הפנייה והעברנו אותה למשרד לטיפול מסודר. נציג יחזור אליך בהקדם."

        escalate_action = self._escalate_to_human(
            phone_key=phone_key, cust=cust, dry_run=dry_run
        )
        reply = sanitize_outbound_reply(f"{reply_prefix}{reply}")
        self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
        return {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sendReply": True,
            "reply": reply,
            "media": [],
            "actions": [{"type": "send_office_email", **alert}, escalate_action],
        }
