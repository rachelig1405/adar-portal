"""ליבת התזמור של סוכן הוואטסאפ בפורטל העובדים (אדר שמואל 26 בע\"מ)."""

from __future__ import annotations

import re
from typing import Any

from .airtable_client import AirtablePortalClient
from .config import ALLOWED_AIRTABLE_ORDER_READ_FIELDS, AgentSettings
from .email_alerts import OfficeEmailAlerter
from .phone_utils import (
    classify_intent,
    format_iso_date_he,
    is_ignored_phone,
    normalize_israeli_phone,
    phones_match,
    sanitize_outbound_reply,
    tomorrow_israel_iso,
)
from .site_api_client import SiteApiClient
from .store import AgentStore
from .whatsapp_sender import MetaWhatsAppSender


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
    ) -> None:
        self.s = settings
        self.airtable = airtable or AirtablePortalClient(settings)
        self.site_api = site_api or SiteApiClient(settings)
        self.alerter = alerter or OfficeEmailAlerter(settings)
        self.sender = sender or MetaWhatsAppSender(settings)
        self.store = store or AgentStore(settings.sqlite_db_path)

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
    ) -> dict[str, Any]:
        norm = normalize_israeli_phone(from_phone)
        phone_key = norm.local or str(from_phone).strip()
        raw_text = str(text or "").strip()[:2000]
        actions: list[dict[str, Any]] = []
        media: list[dict[str, Any]] = []

        # 0. רשימת התעלמות מוחלטת — אפס תגובה ואפס גישה ל-DB
        if is_ignored_phone(from_phone, self.s.extra_ignored_phones):
            return {
                "ok": True,
                "ignored": True,
                "reason": "ignored_phone",
                "intent": "ignored_phone",
                "sendReply": False,
                "reply": None,
                "media": [],
                "actions": [],
            }

        # 1. לחיצות כפתורי תבנית — Make כבר מעדכן Airtable, אסור להפריע
        if message_type in {"button", "interactive"}:
            return {
                "ok": True,
                "ignored": True,
                "reason": "template_button_handled_by_make",
                "intent": "template_button_passthrough",
                "sendReply": False,
                "reply": None,
                "media": [],
                "actions": [],
            }

        # 2. תשובת נציג מ.ס.ש (1-על-1) -> העברת עדכון חזרה ללקוח
        if self.s.whatsapp_mss_rep_phone and phones_match(
            from_phone, self.s.whatsapp_mss_rep_phone
        ):
            m = re.search(r"\b(M\d{4,})\b", raw_text, flags=re.IGNORECASE)
            ticket = self.store.resolve_open_mss_ticket(m.group(1) if m else None)
            if not ticket:
                return {
                    "ok": True,
                    "ignored": False,
                    "reason": "no_open_mss_ticket",
                    "intent": "mss_rep_reply",
                    "sendReply": True,
                    "reply": "לא נמצאה פנייה פתוחה להעברה. אנא ציין מספר פנייה (לדוגמה M0001).",
                    "media": [],
                    "actions": [],
                }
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
            return {
                "ok": True,
                "ignored": False,
                "intent": "mss_rep_reply",
                "sendReply": True,
                "reply": f"העדכון התקבל והועבר ללקוח {ticket['customer_name']} ({ticket['ticket_id']}).",
                "media": [],
                "actions": actions,
            }

        # 3. בדיקת מתג מקומי של הפורטל (`mode = human` -> נציגה מטפלת, הבוט שותק!)
        if self.store.get_conversation_mode(phone_key) == "human":
            self.store.upsert_conversation(phone_key, mode="human")
            self.store.log_message(
                phone=phone_key, direction="in", sender="customer", text=raw_text, intent="human_mode"
            )
            return {
                "ok": True,
                "ignored": True,
                "reason": "human_takeover_portal",
                "intent": "human_takeover",
                "sendReply": False,
                "reply": None,
                "media": [],
                "actions": [],
            }

        intent = classify_intent(
            raw_text,
            message_type=message_type,
            is_delivery_note_template_reply=is_delivery_note_template_reply,
        )

        # רישום הודעה נכנסת ביומן הפורטל
        self.store.upsert_conversation(phone_key)
        self.store.log_message(
            phone=phone_key, direction="in", sender="customer", text=raw_text, intent=intent
        )

        # 4. שאלות פורטל Airtable + תגובה חופשית להערות אספקה
        if intent in {
            "driver_eta",
            "delivery_date",
            "pallets_count",
            "delivery_address",
            "delivery_note_reply",
        }:
            return self._handle_portal_intent(
                phone_key=phone_key,
                raw_text=raw_text,
                intent=intent,
                context_order_record_id=context_order_record_id,
                dry_run=dry_run,
            )

        # 5. דיווח חוסרים / עודפים / זיכויים / הנחות -> אימות + מייל למשרד בלבד
        if intent in {"issue_or_credit", "allocation_number"}:
            return self._handle_office_alert_intent(
                phone_key=phone_key, raw_text=raw_text, intent=intent, dry_run=dry_run
            )

        # 6. שאלות אתר / מלאי / צפי / מחירים / הזמנות / חשבוניות -> העברה מאובטחת ל-adar26.co.il
        site_res = self.site_api.ask(
            from_phone=phone_key,
            text=raw_text,
            message_type=message_type,
            image_url=image_url,
            dry_run=dry_run,
        )
        reply = sanitize_outbound_reply(site_res.get("reply") or "")
        media = list(site_res.get("media") or [])
        actions.extend(site_res.get("actions") or [])
        if reply:
            self.store.log_message(
                phone=phone_key, direction="out", sender="bot", text=reply, intent=intent
            )
        return {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sendReply": bool(reply),
            "reply": reply or None,
            "media": media,
            "actions": actions,
        }

    def _authenticate_portal(self, phone_key: str) -> tuple[str, Any]:
        status, data = self.airtable.find_customer_by_phone(phone_key)
        if status == "matched" and data is not None:
            self.store.upsert_conversation(
                phone_key,
                customer_name=data.company_name,
                customer_number=data.customer_number,
            )
        return status, data

    def _unverified_reply(self, status: str) -> str:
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
        dry_run: bool,
    ) -> dict[str, Any]:
        status, cust = self._authenticate_portal(phone_key)
        if status != "matched" or cust is None:
            reply = self._unverified_reply(status)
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

        # כיבוד שדה `סטטוס שיחה = נציג` מתוך Airtable!
        if self.airtable.is_human_takeover_active(cust.customer_number):
            self.store.upsert_conversation(phone_key, mode="human")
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
                    "תודה! הערת האספקה שלך עודכנה בהזמנה."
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
                reply = "לא מופיעה לנו הזמנה מתוכננת להיום עבורך. העברנו התראה למשרד והם יחזרו אליך בהקדם."

        elif intent == "delivery_date":
            open_orders = self.airtable.get_open_delivery_orders(cust_num)
            if not open_orders:
                reply = "אין כרגע הזמנות פתוחות שממתינות לאספקה (לא כולל הזמנות שכבר הועמסו או נשלחו)."
            else:
                lines = [
                    f"• הזמנה {o.order_number or '—'}: תאריך אספקה {format_iso_date_he(o.delivery_date)}"
                    for o in open_orders[:5]
                ]
                reply = "מועדי האספקה להזמנות הפתוחות שלך:\n" + "\n".join(lines)

        elif intent == "pallets_count":
            orders = self.airtable.get_orders_for_customer(cust_num, max_records=20)
            asks_tomorrow = "מחר" in raw_text
            tmr = tomorrow_israel_iso()
            selected = [o for o in orders if o.delivery_date == tmr] if asks_tomorrow else orders[:3]
            if not selected:
                reply = (
                    f"לא מופיעה כרגע הזמנה לאספקה מחר ({format_iso_date_he(tmr)})."
                    if asks_tomorrow
                    else "לא נמצאו הזמנות פעילות עבורך כרגע."
                )
            else:
                lines = []
                for o in selected:
                    if o.pallets_count is None:
                        lines.append(
                            f"• הזמנה {o.order_number or '—'}: עדיין בהכנה — טרם הוזנה כמות משטחים סופית."
                        )
                    else:
                        lines.append(
                            f"• הזמנה {o.order_number or '—'} ({format_iso_date_he(o.delivery_date)}): {o.pallets_count} משטחים"
                        )
                reply = "\n".join(lines)

        else:  # delivery_address
            orders = self.airtable.get_orders_for_customer(cust_num, max_records=10)
            if not orders:
                reply = "לא נמצאה הזמנה פעילה בפורטל עבורך כרגע."
            else:
                target = orders[0]
                addr = ", ".join(p for p in (target.address, target.city) if p)
                reply = (
                    f"כתובת המשלוח להזמנה {target.order_number or '—'}: {addr}"
                    if addr
                    else f"לא הוזנה כתובת משלוח להזמנה {target.order_number or '—'}."
                )

        reply = sanitize_outbound_reply(reply)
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
        self, *, phone_key: str, raw_text: str, intent: str, dry_run: bool
    ) -> dict[str, Any]:
        status, cust = self._authenticate_portal(phone_key)
        if status != "matched" or cust is None:
            reply = self._unverified_reply(status)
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

        if intent == "allocation_number":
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

        reply = sanitize_outbound_reply(reply)
        self.store.log_message(phone=phone_key, direction="out", sender="bot", text=reply, intent=intent)
        return {
            "ok": True,
            "ignored": False,
            "intent": intent,
            "sendReply": True,
            "reply": reply,
            "media": [],
            "actions": [{"type": "send_office_email", **alert}],
        }
