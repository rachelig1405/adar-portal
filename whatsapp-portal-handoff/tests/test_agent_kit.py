"""בדיקות אוטומטיות מלאות לחבילת סוכן הוואטסאפ (ללא חיבור לרשת או טוקנים אמיתיים)."""

from __future__ import annotations

import hashlib
import hmac
import os
import tempfile
import unittest

from whatsapp_agent.airtable_client import (
    PortalCustomer,
    PortalOrder,
    escape_formula_string,
)
from whatsapp_agent.config import (
    ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS,
    ALLOWED_AIRTABLE_ORDER_READ_FIELDS,
    AgentSettings,
)
from whatsapp_agent.email_alerts import build_office_alert_html
from whatsapp_agent.orchestrator import WhatsAppAgentService
from whatsapp_agent.phone_utils import (
    classify_intent,
    format_iso_date_he,
    is_ignored_phone,
    normalize_israeli_phone,
    phones_match,
    sanitize_outbound_reply,
    today_israel_iso,
    verify_meta_signature,
)
from whatsapp_agent.store import AgentStore


class FakeAirtable:
    def __init__(self, customers=None, orders=None):
        self.customers = customers or {}
        self.orders = orders or {}
        self.note_updates = []

    def find_customer_by_phone(self, phone):
        for p, cust in self.customers.items():
            if phones_match(p, phone):
                return ("matched", cust)
        return ("not_found", None)

    def get_orders_for_customer(self, customer_number, max_records=30):
        return list(self.orders.get(customer_number, []))[:max_records]

    def is_human_takeover_active(self, customer_number):
        return any(o.conversation_status == "נציג" for o in self.orders.get(customer_number, []))

    def get_open_delivery_orders(self, customer_number):
        return [
            o
            for o in self.orders.get(customer_number, [])
            if o.status not in {"הועמס", "נשלח ללקוח"}
        ]

    def get_delivery_today(self, customer_number, today_iso=None):
        day = today_iso or today_israel_iso()
        todays = [o for o in self.orders.get(customer_number, []) if o.delivery_date == day]
        return (bool(todays), day, todays)

    def update_delivery_note_only(self, *, record_id, customer_number, new_note_text, dry_run=False):
        self.note_updates.append((record_id, customer_number, new_note_text, dry_run))
        return {"ok": False, "reason": "note_write_disabled", "preview": new_note_text}


class FakeSiteApi:
    def __init__(self):
        self.calls = []

    def ask(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "ok": True,
            "reply": "פריט 16232 זמין במלאי (50 יח׳). צירפתי תמונה לאימות.",
            "media": [{"type": "image", "url": "https://adar26.co.il/img/16232.jpg"}],
            "actions": [],
        }


class FakeAlerter:
    def __init__(self):
        self.alerts = []

    def send_alert(self, **kwargs):
        self.alerts.append(kwargs)
        return {"executed": False, "to": "adarshmuel26@gmail.com", "subject": kwargs["subject"]}


class FakeSender:
    def __init__(self):
        self.sent = []

    def send_text(self, to, text, *, dry_run=False):
        self.sent.append(("text", to, text, dry_run))
        return {"ok": not dry_run, "to": to}


class WhatsAppPortalKitTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_wa.db")
        self.settings = AgentSettings(
            sqlite_db_path=self.db_path,
            whatsapp_mss_rep_phone="0529998888",
            whatsapp_app_secret="test_meta_secret",
        )
        self.cust = PortalCustomer(
            record_id="recC1",
            customer_number="29606309",
            company_name="חנות בדיקה",
            contact_name="יוסי",
            phone="050-1234567",
            address="הראשי 10",
            city="תל אביב",
        )
        today = today_israel_iso()
        self.orders = [
            PortalOrder("recO1", "6506023", today, "בליקוט", None, "הראשי 10", "תל אביב", None, None, "אוטומטי"),
            PortalOrder("recO2", "6506024", "2027-01-15", "מלוקט", 4, "הראשי 10", "תל אביב", None, None, "אוטומטי"),
            PortalOrder("recO3", "6506025", "2026-12-20", "הועמס", 2, "הראשי 10", "תל אביב", None, None, "אוטומטי"),
        ]
        self.airtable = FakeAirtable({"0501234567": self.cust}, {"29606309": self.orders})
        self.site = FakeSiteApi()
        self.alerter = FakeAlerter()
        self.sender = FakeSender()
        self.store = AgentStore(self.db_path)
        self.svc = WhatsAppAgentService(
            self.settings,
            airtable=self.airtable,
            site_api=self.site,
            alerter=self.alerter,
            sender=self.sender,
            store=self.store,
        )

    def tearDown(self):
        self.store.close()
        self.tmpdir.cleanup()

    def test_phone_normalization_and_ignore_list(self):
        self.assertEqual(normalize_israeli_phone("050-296-0511").canonical, "972502960511")
        self.assertEqual(normalize_israeli_phone("+972 53 272 0500").canonical, "972532720500")
        self.assertEqual(normalize_israeli_phone("00972533387337").canonical, "972533387337")
        for p in ["0502960511", "+972502960511", "053-2720500", "972533387337"]:
            self.assertTrue(is_ignored_phone(p))
            res = self.svc.handle_incoming(from_phone=p, text="יש מלאי?")
            self.assertTrue(res["ignored"])
            self.assertFalse(res["sendReply"])
        self.assertFalse(is_ignored_phone("0501234567"))
        self.assertEqual(len(self.site.calls), 0)

    def test_template_button_passthrough(self):
        res = self.svc.handle_incoming(from_phone="0501234567", text="כן", message_type="button")
        self.assertTrue(res["ignored"])
        self.assertEqual(res["reason"], "template_button_handled_by_make")

    def test_allowlists_and_formula_escape(self):
        self.assertEqual(ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS, ("הערות אספקה",))
        for bad in ("שעת התחלה", "שעת סיום", "עובדים", "שם עובד", "שורות ליקוט", "סוכן"):
            self.assertNotIn(bad, ALLOWED_AIRTABLE_ORDER_READ_FIELDS)
        self.assertEqual(escape_formula_string("a'b\\c"), "a\\'b\\\\c")

    def test_all_intents(self):
        cases = [
            ("מתי הנהג מגיע?", "driver_eta"),
            ("עדיין לא קיבלתי את הסחורה", "driver_eta"),
            ("כמה משטחים אני מקבל מחר?", "pallets_count"),
            ("לאיזה כתובת נשלחת ההזמנה?", "delivery_address"),
            ("מתי אני מקבל את ההזמנה שלי?", "delivery_date"),
            ("אפשר מספר הקצאה?", "allocation_number"),
            ("היה חוסר ואבקש זיכוי", "issue_or_credit"),
            ("תשלח חשבונית וכרטסת", "invoice_or_ledger"),
            ("מה המחיר של 16232?", "order_export_or_price"),
            ("אני רוצה להזמין", "new_order_request"),
            ("האם מוצר 16232 במלאי?", "stock_or_eta"),
        ]
        for txt, expected in cases:
            self.assertEqual(classify_intent(txt), expected, txt)

    def test_open_delivery_excludes_loaded_and_sent(self):
        res = self.svc.handle_incoming(from_phone="0501234567", text="מתי אני מקבל את ההזמנה שלי?")
        self.assertIn("6506024", res["reply"])
        self.assertNotIn("6506025", res["reply"])  # הועמס -> מוסתר!

    def test_empty_pallets_message(self):
        res = self.svc.handle_incoming(from_phone="0501234567", text="כמה משטחים בהזמנה?")
        self.assertIn("עדיין בהכנה", res["reply"])

    def test_address_only(self):
        res = self.svc.handle_incoming(from_phone="0501234567", text="לאיזה כתובת נשלחת ההזמנה?")
        self.assertIn("הראשי 10, תל אביב", res["reply"])

    def test_driver_today_and_mss_reply_relay(self):
        res = self.svc.handle_incoming(from_phone="0501234567", text="מתי הנהג מגיע היום?")
        self.assertEqual(res["actions"][0]["type"], "send_mss_inquiry")
        tid = res["actions"][0]["ticketId"]

        # נציג מ.ס.ש עונה בהודעה 1-על-1 -> הבוט מעביר ללקוח
        relay = self.svc.handle_incoming(
            from_phone="0529998888", text=f"{tid} הנהג מגיע בעוד 25 דקות"
        )
        self.assertEqual(relay["intent"], "mss_rep_reply")
        self.assertEqual(relay["actions"][0]["type"], "relay_mss_reply_to_customer")
        self.assertIn("25 דקות", relay["actions"][0]["text"])

    def test_driver_no_order_today_alerts_office(self):
        self.orders[0] = PortalOrder("recO1", "6506023", "2027-01-10", "בליקוט", 1, "הראשי 10", "תל אביב", None, None, "אוטומטי")
        res = self.svc.handle_incoming(from_phone="0501234567", text="איפה הנהג? עדיין לא קיבלתי")
        self.assertEqual(len(self.alerter.alerts), 1)
        self.assertIn("ללא הזמנה להיום", self.alerter.alerts[0]["subject"])

    def test_human_takeover_airtable_silences_bot(self):
        self.orders[0] = PortalOrder("recO1", "6506023", today_israel_iso(), "בליקוט", 1, "הראשי 10", "תל אביב", None, None, "נציג")
        res = self.svc.handle_incoming(from_phone="0501234567", text="לאיזה כתובת נשלחת ההזמנה?")
        self.assertTrue(res["ignored"])
        self.assertEqual(res["reason"], "human_takeover_airtable")

    def test_credit_and_allocation_alert_office(self):
        self.svc.handle_incoming(from_phone="0501234567", text="יש חוסר ומבקש זיכוי")
        self.svc.handle_incoming(from_phone="0501234567", text="אפשר מספר הקצאה לחשבונית?")
        self.assertEqual(len(self.alerter.alerts), 2)

    def test_stock_forwards_to_site_api(self):
        res = self.svc.handle_incoming(from_phone="0540000000", text="האם יש 16232 במלאי?")
        self.assertFalse(res["ignored"])
        self.assertEqual(len(self.site.calls), 1)
        self.assertEqual(len(res["media"]), 1)

    def test_delivery_note_reply_gated(self):
        res = self.svc.handle_incoming(
            from_phone="0501234567",
            text="נא להגיע אחרי 10:00",
            is_delivery_note_template_reply=True,
        )
        self.assertEqual(len(self.airtable.note_updates), 1)
        self.assertEqual(res["actions"][0]["reason"], "note_write_disabled")

    def test_security_helpers(self):
        self.assertNotIn("<script>", build_office_alert_html(
            badge="b", title="t", customer_name="<script>alert(1)</script>",
            customer_number="1", phone="050", details="d",
        ))
        self.assertIn("[מוסתר]", sanitize_outbound_reply("leak cost_price AIRTABLE_TOKEN"))
        raw = b'{"hello":"world"}'
        sig = "sha256=" + hmac.new(b"sec", raw, hashlib.sha256).hexdigest()
        self.assertTrue(verify_meta_signature(raw, sig, "sec"))
        self.assertFalse(verify_meta_signature(raw, "sha256=bad", "sec"))
        self.assertEqual(format_iso_date_he("2026-12-23"), "23/12/2026")


if __name__ == "__main__":
    unittest.main()
