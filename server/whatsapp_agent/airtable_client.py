"""לקוח Airtable מוקשח לפורטל העובדים (קריאה בלבד בברירת מחדל).

אימות שדות קפדני:
- לקוחות: רק 6 שדות מותרים.
- הזמנות: רק 12 שדות מותרים (ללא זמני ליקוט, עובדים, עלויות, סוכנים או הערות פנימיות).
- כתיבה: חסומה לגמרי אלא אם ENABLE_AIRTABLE_NOTE_WRITE=true, וגם אז אך ורק לשדה `הערות אספקה`
  לאחר אימות בעלות של ההזמנה מול מספר הלקוח המאומת!
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import (
    ALLOWED_AIRTABLE_CUSTOMER_FIELDS,
    ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS,
    ALLOWED_AIRTABLE_ORDER_READ_FIELDS,
    EXCLUDED_OPEN_DELIVERY_STATUSES,
    AgentSettings,
)
from .phone_utils import (
    is_past_delivery_date,
    normalize_israeli_phone,
    phones_match,
    today_israel_iso,
)


@dataclass(frozen=True)
class PortalCustomer:
    record_id: str
    customer_number: str
    company_name: str
    contact_name: str
    phone: str
    address: str
    city: str
    chat_status: str = ""


@dataclass(frozen=True)
class PortalOrder:
    record_id: str
    order_number: str
    delivery_date: str | None
    status: str | None
    pallets_count: float | None
    address: str
    city: str
    delivery_notes: str | None
    delivery_approval: str | None
    conversation_status: str | None
    in_forecast: bool = False


def escape_formula_string(value: str) -> str:
    """מונע הזרקת נוסחאות ב-filterByFormula של Airtable."""
    return str(value).replace("\\", "\\\\").replace("'", "\\'")


def _first_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        for item in val:
            s = _first_str(item)
            if s:
                return s
        return ""
    return str(val).strip()


def _num_or_none(val: Any) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, list):
        return _num_or_none(val[0]) if val else None
    try:
        n = float(val)
        return int(n) if n.is_integer() else n
    except (TypeError, ValueError):
        return None


def _is_in_forecast(val: Any) -> bool:
    """מזהה אם שדה `בצפי` ב-Airtable שווה 1 (תומך במספר, נוסחה, טקסט או Checkbox)."""
    if val is None:
        return False
    if isinstance(val, list):
        return any(_is_in_forecast(x) for x in val)
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val == 1
    s = str(val).strip().lower()
    return s in {"1", "1.0", "true", "כן"}


class AirtablePortalClient:
    def __init__(self, settings: AgentSettings) -> None:
        self.s = settings

    @property
    def configured(self) -> bool:
        return self.s.airtable_configured

    def _get_records(
        self,
        table_id: str,
        fields: tuple[str, ...],
        formula: str | None = None,
        max_records: int = 50,
    ) -> list[dict[str, Any]]:
        if not self.configured:
            return []

        params: list[tuple[str, str]] = [("fields[]", f) for f in fields]
        if formula:
            params.append(("filterByFormula", formula))
        params.append(("pageSize", str(min(100, max(1, max_records)))))

        records: list[dict[str, Any]] = []
        offset: str | None = None

        for _ in range(3):
            q = list(params)
            if offset:
                q.append(("offset", offset))
            url = (
                f"https://api.airtable.com/v0/"
                f"{urllib.parse.quote(self.s.airtable_base_id, safe='')}/"
                f"{urllib.parse.quote(table_id, safe='')}?"
                f"{urllib.parse.urlencode(q)}"
            )
            req = urllib.request.Request(
                url,
                headers={"Authorization": f"Bearer {self.s.airtable_token}"},
                method="GET",
            )
            data: dict[str, Any] = {}
            for attempt in range(2):
                try:
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                    break
                except urllib.error.HTTPError as e:
                    if e.code in {429, 500, 502, 503} and attempt == 0:
                        time.sleep(0.35)
                        continue
                    raise
            batch = data.get("records") or []
            records.extend(batch)
            offset = data.get("offset")
            if not offset or len(records) >= max_records:
                break

        return records[:max_records]

    def find_customer_by_phone(
        self, phone: str
    ) -> tuple[str, PortalCustomer | list[PortalCustomer] | None]:
        """מחזיר ('matched', PortalCustomer) | ('ambiguous', list) | ('not_found', None) | ('unconfigured', None)."""
        if not self.configured:
            return ("unconfigured", None)

        norm = normalize_israeli_phone(phone)
        if not norm.valid or len(norm.tail9) < 7:
            return ("not_found", None)

        suffix7 = escape_formula_string(norm.tail9[-7:])
        formula = f"FIND('{suffix7}', REGEX_REPLACE({{טלפון}}&'', '[^0-9]', '')) > 0"
        rows = self._get_records(
            self.s.airtable_customers_table,
            ALLOWED_AIRTABLE_CUSTOMER_FIELDS,
            formula,
            max_records=20,
        )

        exact: dict[str, PortalCustomer] = {}
        for r in rows:
            f = r.get("fields") or {}
            c = PortalCustomer(
                record_id=r["id"],
                customer_number=_first_str(f.get("מספר לקוח")),
                company_name=_first_str(f.get("שם לקוח")),
                contact_name=_first_str(f.get("שם איש קשר")),
                phone=_first_str(f.get("טלפון")),
                address=_first_str(f.get("כתובת")),
                city=_first_str(f.get("עיר")),
                chat_status=_first_str(f.get("סטטוס שיחה")),
            )
            if phones_match(c.phone, phone):
                key = c.customer_number or c.record_id
                exact.setdefault(key, c)

        items = list(exact.values())
        if not items:
            return ("not_found", None)
        if len(items) == 1:
            return ("matched", items[0])
        return ("ambiguous", items)

    def get_orders_for_customer(
        self, customer_number: str, max_records: int = 30
    ) -> list[PortalOrder]:
        clean = str(customer_number or "").strip()
        if not self.configured or not clean:
            return []

        escaped = escape_formula_string(clean)
        formula = f"ARRAYJOIN({{מספר לקוח}}, ',') = '{escaped}'"
        rows = self._get_records(
            self.s.airtable_orders_table,
            ALLOWED_AIRTABLE_ORDER_READ_FIELDS,
            formula,
            max_records=max_records,
        )

        orders: list[PortalOrder] = []
        for r in rows:
            f = r.get("fields") or {}
            raw_nums = f.get("מספר לקוח")
            num_list = (
                [str(x or "").strip() for x in raw_nums]
                if isinstance(raw_nums, list)
                else [str(raw_nums or "").strip()]
            )
            if clean not in num_list:
                continue  # אימות בעלות קשיח בצד שרת
            raw_date = _first_str(f.get("תאריך אספקה"))
            orders.append(
                PortalOrder(
                    record_id=r["id"],
                    order_number=_first_str(f.get("מספר הזמנה")),
                    delivery_date=raw_date[:10] if raw_date else None,
                    status=_first_str(f.get("סטטוס")) or None,
                    pallets_count=_num_or_none(f.get("כמות משטחים")),
                    address=_first_str(f.get("כתובת")),
                    city=_first_str(f.get("עיר")),
                    delivery_notes=_first_str(f.get("הערות אספקה")) or None,
                    delivery_approval=_first_str(f.get("אישור אספקה")) or None,
                    conversation_status=_first_str(f.get("סטטוס שיחה")) or None,
                    in_forecast=_is_in_forecast(f.get("בצפי")),
                )
            )

        orders.sort(key=lambda o: o.delivery_date or "", reverse=True)
        return orders

    
    def get_customer_chat_status(self, customer_record_id: str) -> str | None:
        """קריאת השדה `סטטוס שיחה` מרשומת הלקוח ב-Airtable (ריק = אין שיחה פעילה; None = שגיאת תקשורת)."""
        if not self.configured or not customer_record_id:
            return ""

        url = (
            f"https://api.airtable.com/v0/"
            f"{urllib.parse.quote(self.s.airtable_base_id, safe='')}/"
            f"{urllib.parse.quote(self.s.airtable_customers_table, safe='')}/"
            f"{urllib.parse.quote(customer_record_id, safe='')}"
        )

        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.s.airtable_token}"
            },
            method="GET",
        )

        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                record = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"CUSTOMER CHAT STATUS ERROR ({type(e).__name__}): {e}", flush=True)
            return None

        status = _first_str(
            record.get("fields", {}).get("סטטוס שיחה")
        )

        print(
            "CUSTOMER CHAT STATUS:",
            "customer_record=", customer_record_id,
            "status=", repr(status),
            flush=True
        )
        return status

    def is_human_takeover_active(self, customer_record_id: str) -> bool:
        """
        בדיקת מצב השיחה בטבלת לקוחות.
        ריק (ברירת מחדל) או 'אוטומטי' מאפשרים טיפול של הבוט;
        כל ערך אחר (למשל 'נציג') חוסם מענה אוטומטי.
        """
        status = self.get_customer_chat_status(customer_record_id)
        return bool(status) and status != "אוטומטי"

    def get_open_delivery_orders(self, customer_number: str) -> list[PortalOrder]:
        """הזמנות פתוחות לשאלת מועד אספקה — ללא 'הועמס', 'נשלח ללקוח' והזמנות שתאריך האספקה שלהן כבר עבר."""
        orders = self.get_orders_for_customer(customer_number, max_records=30)
        today = today_israel_iso()
        filtered = [
            o
            for o in orders
            if (not o.status or o.status not in EXCLUDED_OPEN_DELIVERY_STATUSES)
            and not is_past_delivery_date(o.delivery_date, today)
        ]
        filtered.sort(key=lambda o: o.delivery_date or "9999-12-31")
        return filtered

    def get_shipped_delivery_orders(self, customer_number: str) -> list[PortalOrder]:
        """היסטוריית הזמנות שכבר הועמסו או נשלחו ללקוח (מהחדשה לישנה)."""
        orders = self.get_orders_for_customer(customer_number, max_records=30)
        shipped = [
            o for o in orders if o.status and o.status in EXCLUDED_OPEN_DELIVERY_STATUSES
        ]
        shipped.sort(key=lambda o: o.delivery_date or "", reverse=True)
        return shipped

    def get_delivery_today(
        self, customer_number: str, today_iso: str | None = None
    ) -> tuple[bool, str, list[PortalOrder]]:
        day = today_iso or today_israel_iso()
        orders = self.get_orders_for_customer(customer_number, max_records=30)
        today_orders = [o for o in orders if o.delivery_date == day]
        return (bool(today_orders), day, today_orders)

    def update_delivery_note_only(
        self,
        *,
        record_id: str,
        customer_number: str,
        new_note_text: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """כתיבה מוגנת אך ורק לשדה `הערות אספקה`, רק כש-ENABLE_AIRTABLE_NOTE_WRITE=true."""
        clean_note = str(new_note_text or "").strip()[:1000]
        if dry_run or not self.s.enable_airtable_note_write:
            return {
                "ok": False,
                "reason": "note_write_disabled",
                "field": ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS[0],
                "preview": clean_note,
            }
        if not self.configured:
            return {"ok": False, "reason": "airtable_unconfigured"}

        try:
            own_orders = self.get_orders_for_customer(customer_number, max_records=50)
        except Exception as e:
            return {"ok": False, "reason": f"airtable_err_{type(e).__name__}"}
        target = next((o for o in own_orders if o.record_id == record_id), None)
        if not target:
            return {"ok": False, "reason": "order_ownership_mismatch"}

        existing = f"{target.delivery_notes}\n" if target.delivery_notes else ""
        merged = f"{existing}{clean_note}"[:2000]
        field_name = ALLOWED_AIRTABLE_NOTE_WRITE_FIELDS[0]

        url = (
            f"https://api.airtable.com/v0/"
            f"{urllib.parse.quote(self.s.airtable_base_id, safe='')}/"
            f"{urllib.parse.quote(self.s.airtable_orders_table, safe='')}/"
            f"{urllib.parse.quote(record_id, safe='')}"
        )
        body = json.dumps({"fields": {field_name: merged}}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.s.airtable_token}",
                "Content-Type": "application/json",
            },
            method="PATCH",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                if 200 <= resp.status < 300:
                    return {"ok": True, "reason": "updated", "field": field_name, "value": merged}
                return {"ok": False, "reason": f"airtable_http_{resp.status}"}
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            print(f"AIRTABLE NOTE PATCH ERROR ({e.code}): {err_body}", flush=True)
            return {"ok": False, "reason": f"airtable_http_{e.code}", "detail": err_body}
        except Exception as e:
            print(f"AIRTABLE NOTE PATCH ERROR ({type(e).__name__}): {e}", flush=True)
            return {"ok": False, "reason": f"airtable_err_{type(e).__name__}"}

    def set_conversation_status(
        self,
        *,
        record_id: str,
        customer_number: str,
        status: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """סנכרון מתג `אוטומטי` / `נציג` לשדה `סטטוס שיחה` בלבד (מוגן בדגל נפרד)."""
        if status not in {"אוטומטי", "נציג"}:
            return {"ok": False, "reason": "invalid_status"}
        if dry_run or not self.s.enable_airtable_status_write:
            return {"ok": False, "reason": "status_write_disabled", "preview": status}
        if not self.configured:
            return {"ok": False, "reason": "airtable_unconfigured"}

        try:
            own_orders = self.get_orders_for_customer(customer_number, max_records=50)
        except Exception as e:
            return {"ok": False, "reason": f"airtable_err_{type(e).__name__}"}
        if not any(o.record_id == record_id for o in own_orders):
            return {"ok": False, "reason": "order_ownership_mismatch"}

        url = (
            f"https://api.airtable.com/v0/"
            f"{urllib.parse.quote(self.s.airtable_base_id, safe='')}/"
            f"{urllib.parse.quote(self.s.airtable_orders_table, safe='')}/"
            f"{urllib.parse.quote(record_id, safe='')}"
        )
        body = json.dumps({"fields": {"סטטוס שיחה": status}}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.s.airtable_token}",
                "Content-Type": "application/json",
            },
            method="PATCH",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return {"ok": 200 <= resp.status < 300, "status": status}
        except urllib.error.HTTPError as e:
            return {"ok": False, "reason": f"airtable_http_{e.code}"}
        except Exception as e:
            return {"ok": False, "reason": f"airtable_err_{type(e).__name__}"}

    def set_customer_conversation_status(
        self,
        *,
        customer_record_id: str,
        status: str | None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """עדכון או איפוס השדה `סטטוס שיחה` בטבלת הלקוחות (`'אוטומטי'`, `'נציג'`, או ריק/None)."""
        clean_status = (status or "").strip() or None
        if clean_status not in {None, "אוטומטי", "נציג"}:
            return {"ok": False, "reason": "invalid_status"}
        if not customer_record_id:
            return {"ok": False, "reason": "missing_customer_record_id"}
        if dry_run or not self.s.enable_airtable_status_write:
            return {
                "ok": False,
                "reason": "dry_run" if dry_run else "status_write_disabled",
                "recordId": customer_record_id,
                "preview": clean_status,
            }
        if not self.configured:
            return {"ok": False, "reason": "airtable_unconfigured"}

        url = (
            f"https://api.airtable.com/v0/"
            f"{urllib.parse.quote(self.s.airtable_base_id, safe='')}/"
            f"{urllib.parse.quote(self.s.airtable_customers_table, safe='')}/"
            f"{urllib.parse.quote(customer_record_id, safe='')}"
        )
        body = json.dumps({"fields": {"סטטוס שיחה": clean_status}}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.s.airtable_token}",
                "Content-Type": "application/json",
            },
            method="PATCH",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return {
                    "ok": 200 <= resp.status < 300,
                    "recordId": customer_record_id,
                    "status": clean_status,
                }
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            print(f"AIRTABLE STATUS PATCH ERROR ({e.code}): {err_body}", flush=True)
            return {
                "ok": False,
                "recordId": customer_record_id,
                "reason": f"airtable_http_{e.code}",
                "detail": err_body,
            }
        except Exception as e:
            return {
                "ok": False,
                "recordId": customer_record_id,
                "reason": f"airtable_err_{type(e).__name__}",
            }
