# import os
# from pydantic import BaseModel 
# from datetime import datetimee,date
# import requests

# from datetime import datetime
# from zoneinfo import ZoneInfo

# from fastapi import HTTPException
# from pydantic import BaseModel

# from DB import (
#     airtable_headers,
#     get_all_airtable_records,
#     update_order_workflow
# )
# AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
# AIRTABLE_LOADINGS_TABLE = os.getenv(
#     "AIRTABLE_LOADINGS_TABLE"
# )

# AIRTABLE_LOADING_SCANS_TABLE = os.getenv(
#     "AIRTABLE_LOADING_SCANS_TABLE"
# )
# AIRTABLE_ORDERS_TABLE = os.getenv(
#     "AIRTABLE_ORDERS_TABLE"
# )
# class ScanRequest(BaseModel):
#     order_number: str
#     worker_id: str
#     invoice_number: str | None = None
#     notes: str | None = None
#     confirm_overage: bool = False
#     confirm_not_in_forecast: bool = False
#     confirm_not_in_line: bool = False
# #פונקציה למציאת או יצירת העמסה
# def get_today_open_loading():
#     now = datetime.now(
#         ZoneInfo("Asia/Jerusalem")
#     )

#     today = now.date().isoformat()

#     records = get_all_airtable_records(
#         AIRTABLE_LOADINGS_TABLE,
#         filter_formula=(
#             'AND('
#                 'IS_SAME('
#                     '{זמן},'
#                     f'DATETIME_PARSE("{today}"),'
#                     '"day"'
#                 '),'
#                 '{סטטוס}="פתוחה"'
#             ')'
#         ),
#     )

#     if not records:
#         return None

#     return records[0]
# def get_or_create_today_loading():
#     now = datetime.now(
#         ZoneInfo("Asia/Jerusalem")
#     )

#     today = now.date().isoformat()

#     records = get_all_airtable_records(
#         AIRTABLE_LOADINGS_TABLE,
#         filter_formula=(
#             'AND('
#                 'IS_SAME('
#                     '{זמן},'
#                     f'DATETIME_PARSE("{today}"),'
#                     '"day"'
#                 '),'
#                 '{סטטוס}="פתוחה"'
#             ')'
#         ),
#     )

#     # קיימת העמסה פתוחה היום
#     if records:
#         return records[0]

#     # אין - יוצרים העמסה חדשה
#     url = (
#         f"https://api.airtable.com/v0/"
#         f"{AIRTABLE_BASE_ID}/"
#         f"{AIRTABLE_LOADINGS_TABLE}"
#     )

#     fields = {
#         "זמן": now.isoformat(),
#         "סטטוס": "פתוחה",
#     }

#     response = requests.post(
#         url,
#         headers=airtable_headers(),
#         json={"fields": fields},
#         timeout=30,
#     )

#     if response.status_code not in (200, 201):
#         raise HTTPException(
#             status_code=response.status_code,
#             detail=response.text,
#         )

#     return response.json()
# #פונקציה למציאת ההזמנה שנסרקה
# def find_order_by_number(
#     order_number: str
# ):
#     order_number = str(order_number).strip()

#     safe_order_number = (
#         order_number
#         .replace("\\", "\\\\")
#         .replace('"', '\\"')
#     )

#     records = get_all_airtable_records(
#         AIRTABLE_ORDERS_TABLE,
#         filter_formula=(
#             f'({{מספר הזמנה}} & "")='
#             f'"{safe_order_number}"'
#         ),
#     )

#     if not records:
#         raise HTTPException(
#             status_code=404,
#             detail=(
#                 f"הזמנה {order_number} "
#                 "לא נמצאה במערכת"
#             ),
#         )

#     return records[0]
# #פונקיית הסריקה
# def create_loading_scan(
#     scan: ScanRequest
# ):
#     now = datetime.now(
#         ZoneInfo("Asia/Jerusalem")
#     )

#     # --------------------------------
#     # 1. מציאת העמסה של היום
#     # --------------------------------

#     loading = get_today_open_loading()

#     if not loading:
#         return {
#             "success": False,
#             "code": "NO_OPEN_LOADING",
#             "message": "לא קיימת העמסה פתוחה",
#         }

#     loading_id = loading["id"]

#     # --------------------------------
#     # 2. מציאת ההזמנה
#     # --------------------------------

#     order_record = find_order_by_number(
#         scan.order_number
#     )

#     order_id = order_record["id"]

#     order_fields = order_record.get(
#         "fields",
#         {}
#     )
#     in_forecast = (
#     order_fields.get("בצפי", 0)
#     or 0
# )  
#     line= order_fields.get("קו הפצה", "")
    




#     is_not_in_forecast = (
#         int(in_forecast) != 1
#     )
    
#     if (
#     is_not_in_forecast
#     and not scan.confirm_not_in_forecast
    
# ):
#         return {
#             "success": False,
#             "code": "NOT_IN_FORECAST",
#             "message": (
#                 "משטח זה לא מופיע "
#                 "בצפי האספקה להיום."
#             ),
#             "order_number": scan.order_number,
#             "customer": (
#                 order_fields.get(
#                     "שם לקוח",
#                     ""
#                 )
#                 or ""
#             ),
#             "requires_confirmation": True,
#         }
#     if (
#         line!="סוסנא"
#         and not scan.confirm_not_in_line
    
# ):
#         return {
#                 "success": False,
#                 "code": "NOT_IN_LINE",
#                 "message": (
#                     "משטח זה לא מופיע "
#                     "בקו הפצה סוסנא"
#                 ),
#                 "order_number": scan.order_number,
#                 "customer": (
#                     order_fields.get(
#                         "שם לקוח",
#                         ""
#                     )
#                     or ""
#                 ),
#                 "requires_confirmation": True,
#         }
#     #בדיקה אם ההזמנה עברה בדיקה
#     status=order_fields.get("סטטוס", "")
#     if(status!="בבדיקה"):
#         return{
#             "success": False,
#                 "code": "NOT_CHECKED",
#                 "message": (
#                     "אין להעמיס הזמנה שלא נבדקה "
                
#                 ),
#                 "order_number": scan.order_number,
#                 "customer": (
#                     order_fields.get(
#                         "שם לקוח",
#                         ""
#                     )
#                     or ""
#                 ),
#                 "requires_confirmation": True,
#         }
#     # --------------------------------
#     # 3. הצפי שהבודק הזין
#     # --------------------------------

#     expected = (
#         order_fields.get(
#             "כמות משטחים",
#             0
#         )
#         or 0
#     )

#     # --------------------------------
#     # 4. כמה כבר הועמסו
#     # זה שדה Count ב-Airtable
#     # --------------------------------

#     loaded = (
#         order_fields.get(
#             "משטחים שהועמסו",
#             0
#         )
#         or 0
#     )

#     # --------------------------------
#     # 5. בדיקת חריגה מהצפי
#     # --------------------------------

#     is_overage = (
#         expected > 0
#         and loaded >= expected
#     )

#     # אם כבר הגענו לצפי,
#     # לא יוצרים עדיין סריקה.
#     # מחזירים ל-Frontend בקשת אישור.
#     if (
#         is_overage
#         and not scan.confirm_overage
#     ):
#         return {
#             "success": False,
#             "code": "OVER_EXPECTED",
#             "message": (
#                 "הגעת לכמות המשטחים "
#                 "שהוגדרה להזמנה."
#             ),
#             "order_number": scan.order_number,
#             "expected": expected,
#             "loaded": loaded,
#             "remaining": 0,
#             "requires_confirmation": True,
#         }
#     has_exception = (
#         is_overage
#         or is_not_in_forecast
#         or line!="סוסנא"
# )
#     # --------------------------------
#     # 6. יצירת רשומת סריקה
#     # --------------------------------

#     scan_fields = {
#         "תאריך ושעה": now.isoformat(),

#         # Link to הזמנות
#         "הזמנה": [order_id],

#         # Link to עובדים
#         "עובד": [scan.worker_id],

#         # Link to העמסות
#         "העמסות": [loading_id],

#         "יש חריגה": has_exception,
#         "מספר חשבונית": scan.invoice_number
#     }
#     if is_not_in_forecast:
#         scan_fields["סוג החריגה"] = "לא בצפי"

#     elif is_overage:
#         scan_fields["סוג החריגה"] = "מעל הצפי"

#     if line !="סוסנא":
#         scan_fields["סוג החריגה"] = (
#             "לא בקו הפצה סוסנא"
#         )

#     if scan.notes:
#         scan_fields["הערות"] = (
#             scan.notes
#         )

#     url = (
#         f"https://api.airtable.com/v0/"
#         f"{AIRTABLE_BASE_ID}/"
#         f"{AIRTABLE_LOADING_SCANS_TABLE}"
#     )

#     response = requests.post(
#         url,
#         headers=airtable_headers(),
#         json={
#             "fields": scan_fields
#         },
#         timeout=30,
#     )

#     if response.status_code not in (
#         200,
#         201,
#     ):
#         raise HTTPException(
#             status_code=response.status_code,
#             detail=response.text,
#         )

#     created_scan = response.json()

#     # --------------------------------
#     # 7. נתונים להחזרה למסך
#     # --------------------------------

#     loaded_after = loaded + 1

#     remaining = max(
#         expected - loaded_after,
#         0
#     )
#     if remaining==0:
#         update_order_workflow(order_id=order_id,status="הועמס")


#     return {
#         "success": True,

#         "loading_id": loading_id,

#         "scan_id": created_scan["id"],

#         "order_id": order_id,

#         "order_number": scan.order_number,

#         "expected": expected,

#         "loaded": loaded_after,

#         "remaining": remaining,

#         "exception": is_overage,
#     }
# def get_loading_summary():
#     now = datetime.now(
#         ZoneInfo("Asia/Jerusalem")
#     )

#     today = now.date().isoformat()

#     # ==========================================
#     # 1. כל ההזמנות שנמצאות בצפי + קו סוסנא
#     # ==========================================

#     orders = get_all_airtable_records(
#         AIRTABLE_ORDERS_TABLE,
#         filter_formula=(
#             'AND('
#             '{בצפי}=1,'
#             '{קו הפצה}="סוסנא"'
#             ')'
#         )
#     )

#     # ==========================================
#     # 2. כל הסריקות שבוצעו היום
#     # ==========================================

#     scans_today = get_all_airtable_records(
#         AIRTABLE_LOADING_SCANS_TABLE,
#         filter_formula=(
#             'IS_SAME('
#             '{תאריך ושעה},'
#             f'DATETIME_PARSE("{today}"),'
#             '"day"'
#             ')'
#         )
#     )

#     # כל רשומת סריקה = משטח אחד שהועמס
#     total_loaded = len(scans_today)

#     # ==========================================
#     # 3. חישוב הצפי והנותר
#     # ==========================================

#     total_expected = 0
#     total_remaining = 0

#     order_list = []

#     for record in orders:
#         fields = record.get(
#             "fields",
#             {}
#         )

#         expected = (
#             fields.get(
#                 "כמות משטחים",
#                 0
#             )
#             or 0
#         )

#         loaded = (
#             fields.get(
#                 "משטחים שהועמסו",
#                 0
#             )
#             or 0
#         )

#         expected = int(expected)
#         loaded = int(loaded)

#         remaining = max(
#             expected - loaded,
#             0
#         )

#         total_expected += expected

#         # חשוב:
#         # הנותר מחושב לכל הזמנה שבצפי
#         # ולא לפי כלל הסריקות
#         total_remaining += remaining

#         order_list.append({
#             "order_id": record["id"],

#             "order_number": (
#                 fields.get(
#                     "מספר הזמנה",
#                     ""
#                 )
#             ),

#             "customer": (
#                 fields.get(
#                     "שם לקוח",
#                     ""
#                 )
#                 or ""
#             ),

#             "expected": expected,

#             "loaded": loaded,

#             "remaining": remaining,

#             "complete": (
#                 loaded >= expected
#                 and expected > 0
#             ),

#             "over": (
#                 loaded > expected
#             ),
#         })

#     # ==========================================
#     # 4. תשובה
#     # ==========================================

#     return {
#         "success": True,

#         "summary": {
#             "expected": total_expected,

#             # כל הסריקות היום
#             "loaded": total_loaded,

#             # רק מה שעדיין חסר להזמנות שבצפי
#             "remaining": total_remaining,
#         },

#         "orders": order_list,
#     }

"""Loading operations using the existing 'משטחי הזמנות' table.

Replaces writes to 'סריקות העמסה'. Keep the old table untouched until
all UI/routes/summary consumers have been migrated and validated.
"""
import os
import threading
from collections import Counter
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import requests
from fastapi import HTTPException
from pydantic import BaseModel, Field

from DB import airtable_headers, get_all_airtable_records, update_order_workflow

AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_LOADINGS_TABLE = os.getenv("AIRTABLE_LOADINGS_TABLE")
AIRTABLE_ORDERS_TABLE = os.getenv("AIRTABLE_ORDERS_TABLE")
AIRTABLE_LOCATIONS_TABLE = os.getenv("AIRTABLE_LOCATIONS_TABLE")
AIRTABLE_ORDER_PALLETS_TABLE = os.getenv("AIRTABLE_ORDER_PALLETS_TABLE")
TZ = ZoneInfo("Asia/Jerusalem")
_LOAD_LOCK = threading.RLock()  # Per-process only; see deployment caveat.


class ScanRequest(BaseModel):
    order_number: str
    worker_id: str
    location_code: str = Field(min_length=1, max_length=160)
    loading_scan_id: str  # One stable UUID per physical scan, reused on retry.
    invoice_number: str | None = None
    notes: str | None = None
    confirm_overage: bool = False  # Kept for compatibility; does not create extra pallets.
    confirm_not_in_forecast: bool = False
    confirm_not_in_line: bool = False


def _configuration():
    if not all((AIRTABLE_BASE_ID, AIRTABLE_LOADINGS_TABLE,
                AIRTABLE_ORDERS_TABLE, AIRTABLE_LOCATIONS_TABLE,
                AIRTABLE_ORDER_PALLETS_TABLE)):
        raise HTTPException(500, "חסרות הגדרות Airtable להעמסת משטחים")


def _escape_formula(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _pallets():
    return get_all_airtable_records(AIRTABLE_ORDER_PALLETS_TABLE)


def _order_pallets(order_id, pallet_records=None):
    records = _pallets() if pallet_records is None else pallet_records
    return [r for r in records if order_id in (r.get("fields", {}).get("הזמנה") or [])]


def _location_map():
    records = get_all_airtable_records(AIRTABLE_LOCATIONS_TABLE)
    by_name = {}
    by_id = {}
    for record in records:
        name = str(record.get("fields", {}).get("מיקום") or "").strip()
        if name:
            by_name[name] = record["id"]
            by_id[record["id"]] = name
    return by_name, by_id


def _counts(order_id, pallets, loc_names):
    order_rows = _order_pallets(order_id, pallets)
    available = [r for r in order_rows if r.get("fields", {}).get("סטטוס") == "במיקום"]
    loaded = [r for r in order_rows if r.get("fields", {}).get("סטטוס") == "הועמס"]
    by_location = Counter()
    for record in available:
        loc_ids = record.get("fields", {}).get("מיקום") or []
        if not loc_ids:
            by_location["ללא מיקום — דורש בדיקה"] += 1
        else:
            for loc_id in loc_ids:
                by_location[loc_names.get(loc_id, "מיקום לא מזוהה")] += 1
    locations = [{"location": name, "remaining": count}
                 for name, count in sorted(by_location.items())]
    return {"loaded": len(loaded), "remaining": len(available),
            "locations": locations}


def _patch_pallet(pallet_id, fields):
    url = (f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/"
           f"{AIRTABLE_ORDER_PALLETS_TABLE}/{pallet_id}")
    response = requests.patch(url, headers=airtable_headers(),
                              json={"fields": fields}, timeout=30)
    if response.status_code != 200:
        raise HTTPException(502, f"עדכון המשטח נכשל: {response.text[:350]}")
    return response.json()


def _is_today(value):
    if not value:
        return False
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return False
        return dt.astimezone(TZ).date() == datetime.now(TZ).date()
    except ValueError:
        return False


def get_today_open_loading():
    _configuration()
    today = datetime.now(TZ).date().isoformat()
    records = get_all_airtable_records(
        AIRTABLE_LOADINGS_TABLE,
        filter_formula=(
            'AND(IS_SAME({זמן},'
            f'DATETIME_PARSE("{today}"),"day"),'
            '{סטטוס}="פתוחה")'
        ),
    )
    return records[0] if records else None


def get_or_create_today_loading():
    loading = get_today_open_loading()
    if loading:
        return loading
    now = datetime.now(TZ)
    response = requests.post(
        f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_LOADINGS_TABLE}",
        headers=airtable_headers(),
        json={"fields": {"זמן": now.isoformat(), "סטטוס": "פתוחה"}},
        timeout=30,
    )
    if response.status_code not in (200, 201):
        raise HTTPException(response.status_code, response.text[:350])
    return response.json()


def find_order_by_number(order_number):
    records = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
        filter_formula=f'({{מספר הזמנה}} & "")="{_escape_formula(str(order_number).strip())}"',
    )
    if not records:
        raise HTTPException(404, f"הזמנה {order_number} לא נמצאה במערכת")
    return records[0]


def get_order_pallet_locations(order_number):
    """Call from a GET route when an order is selected or scanned."""
    _configuration()
    order = find_order_by_number(order_number)
    _, loc_names = _location_map()
    counts = _counts(order["id"], _pallets(), loc_names)
    fields = order.get("fields", {})
    return {
        "success": True,
        "order_id": order["id"],
        "order_number": fields.get("מספר הזמנה", order_number),
        "customer": fields.get("שם לקוח", ""),
        "expected": int(fields.get("כמות משטחים") or 0),
        **counts,
    }


def create_loading_scan(scan: ScanRequest):
    _configuration()
    try:
        UUID(scan.loading_scan_id)
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(400, "מזהה סריקת העמסה אינו תקין")

    with _LOAD_LOCK:
        loading = get_today_open_loading()
        if not loading:
            return {"success": False, "code": "NO_OPEN_LOADING",
                    "message": "לא קיימת העמסה פתוחה"}
        loading_id = loading["id"]
        order = find_order_by_number(scan.order_number)
        order_id = order["id"]
        fields = order.get("fields", {})
        records = _pallets()
        _, loc_names = _location_map()
        order_rows = _order_pallets(order_id, records)
        expected = int(fields.get("כמות משטחים") or 0)

        # Check idempotency BEFORE rejecting completed orders. Never load twice.
        same_id = [r for r in records if r.get("fields", {}).get("מזהה פעולת העמסה") == scan.loading_scan_id]
        if same_id:
            previous = same_id[0]
            pf = previous.get("fields", {})
            if (order_id not in (pf.get("הזמנה") or []) or
                    loading_id not in (pf.get("העמסה") or []) or
                    pf.get("סטטוס") != "הועמס"):
                raise HTTPException(409, "מזהה סריקת העמסה כבר משויך למשטח אחר")
            counts = _counts(order_id, records, loc_names)
            if counts["remaining"] == 0 and fields.get("סטטוס") == "בבדיקה":
                update_order_workflow(order_id=order_id, status="הועמס")
            return {"success": True, "already_processed": True,
                    "loading_id": loading_id, "scan_id": previous["id"],
                    "order_id": order_id, "order_number": scan.order_number,
                    "expected": expected, **counts, "exception": False}

        forecast = int(fields.get("בצפי") or 0)
        line = fields.get("קו הפצה", "")
        is_not_in_forecast = forecast != 1
        is_not_in_line = line != "סוסנא"
        customer = fields.get("שם לקוח", "") or ""
        if is_not_in_forecast and not scan.confirm_not_in_forecast:
            return {"success": False, "code": "NOT_IN_FORECAST",
                    "message": "משטח זה לא מופיע בצפי האספקה להיום.",
                    "order_number": scan.order_number, "customer": customer,
                    "requires_confirmation": True}
        if is_not_in_line and not scan.confirm_not_in_line:
            return {"success": False, "code": "NOT_IN_LINE",
                    "message": "משטח זה לא מופיע בקו הפצה סוסנא",
                    "order_number": scan.order_number, "customer": customer,
                    "requires_confirmation": True}
        if fields.get("סטטוס") != "בבדיקה":
            return {"success": False, "code": "NOT_CHECKED",
                    "message": "אין להעמיס הזמנה שלא נבדקה",
                    "order_number": scan.order_number, "customer": customer,
                    "requires_confirmation": False}

        location_name = scan.location_code.strip()
        loc_id_by_name, loc_names = _location_map()
        location_id = loc_id_by_name.get(location_name)
        if not location_id:
            return {"success": False, "code": "LOCATION_NOT_FOUND",
                    "message": f"המיקום {location_name} אינו קיים במערכת"}

        # 'First' = oldest creationTime, then stable Airtable record id.
        candidates = sorted(
            (r for r in order_rows if r.get("fields", {}).get("סטטוס") == "במיקום"
             and location_id in (r.get("fields", {}).get("מיקום") or [])),
            key=lambda r: (r.get("createdTime", ""), r["id"]),
        )
        
        if not candidates:
            counts = _counts(
                order_id,
                records,
                loc_names
            )

            available_locations = counts["locations"]

            if counts["remaining"] == 0:
                message = (
                    "לא נותרו משטחים זמינים "
                    "להעמסה עבור הזמנה זו"
                )
            else:
                location_text = ", ".join(
                    f'{loc["location"]}: '
                    f'{loc["remaining"]} משטחים'
                    for loc in available_locations
                )

                message = (
                    f"אין משטחים של הזמנה "
                    f"{scan.order_number} "
                    f"במיקום {location_name}. "
                    f"המיקומים הנכונים: "
                    f"{location_text}"
                )

            return {
                "success": False,
                "code": "NO_PALLET_AT_LOCATION",
                "message": message,
                "order_number": scan.order_number,
                "scanned_location": location_name,
                "expected": expected,
                **counts
            }


        pallet = candidates[0]
        is_exception = is_not_in_forecast or is_not_in_line
        kinds = []
        if is_not_in_forecast:
            kinds.append("לא בצפי")
        if is_not_in_line:
            kinds.append("לא בקו הפצה סוסנא")

        patch = {
            "סטטוס": "הועמס",
            "מיקום": [],
            "העמסה": [loading_id],
            "עובד מעמיס": [scan.worker_id],
            "זמן העמסה": datetime.now(TZ).isoformat(),
            "מזהה פעולת העמסה": scan.loading_scan_id,
            "יש חריגה": is_exception,
        }
        if scan.invoice_number is not None:
            patch["מספר חשבונית"] = scan.invoice_number
        if scan.notes is not None:
            patch["הערות"] = scan.notes
        if kinds:
            # Existing Airtable field is typically single-select; use a known option.
            patch["סוג החריגה"] = "לא בקו הפצה סוסנא" if is_not_in_line else "לא בצפי"

        updated = _patch_pallet(pallet["id"], patch)
        returned_fields = updated.get("fields", {})
        if (updated.get("id") != pallet["id"] or
                returned_fields.get("סטטוס") != "הועמס" or
                returned_fields.get("מיקום") or
                loading_id not in (returned_fields.get("העמסה") or [])):
            raise HTTPException(503, "המשטח עודכן אך האימות נכשל; יש לנסות שוב עם אותו מזהה סריקה")

        # Compute from local snapshot with the updated record, not an eventual index.
        updated_records = [updated if r["id"] == pallet["id"] else r for r in records]
        counts = _counts(order_id, updated_records, loc_names)
        if counts["remaining"] == 0:
            update_order_workflow(order_id=order_id, status="הועמס")

        return {"success": True, "loading_id": loading_id,
                "scan_id": pallet["id"], "order_id": order_id,
                "order_number": scan.order_number, "expected": expected,
                **counts, "exception": is_exception}


def get_loading_summary():
    """Summary based on pallet records, not the legacy loading-scans table."""
    _configuration()
    orders = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
        filter_formula='AND({בצפי}=1,{קו הפצה}="סוסנא")',
    )
    pallets = _pallets()
    _, loc_names = _location_map()
    total_loaded = sum(
        1 for r in pallets if r.get("fields", {}).get("סטטוס") == "הועמס"
        and _is_today(r.get("fields", {}).get("זמן העמסה"))
    )
    total_expected = 0
    total_remaining = 0
    order_list = []
    for record in orders:
        f = record.get("fields", {})
        expected = int(f.get("כמות משטחים") or 0)
        counts = _counts(record["id"], pallets, loc_names)
        loaded = counts["loaded"]
        remaining = counts["remaining"]
        total_expected += expected
        total_remaining += remaining
        order_list.append({
            "order_id": record["id"],
            "order_number": f.get("מספר הזמנה", ""),
            "customer": f.get("שם לקוח", "") or "",
            "expected": expected, "loaded": loaded,
            "remaining": remaining,
            "locations": counts["locations"],
            "complete": remaining == 0 and expected > 0 and loaded >= expected,
            "over": loaded > expected,
        })
    return {"success": True,
            "summary": {"expected": total_expected, "loaded": total_loaded,
                        "remaining": total_remaining},
            "orders": order_list}
import os
from collections import Counter, defaultdict

from fastapi import APIRouter, Request, HTTPException
from Auth import active_worker
from DB import get_all_airtable_records

router = APIRouter(prefix="/api/loading", tags=["Loading forecast preview"])


def _env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(500, f"חסרה הגדרת שרת: {name}")
    return value


@router.get("/forecast-locations")
def forecast_locations(request: Request):
    active_worker(request)

    orders = get_all_airtable_records(
        _env("AIRTABLE_ORDERS_TABLE"),
        filter_formula="{בצפי}=1",
    )
    pallets = get_all_airtable_records(_env("AIRTABLE_ORDER_PALLETS_TABLE"))
    locations = get_all_airtable_records(_env("AIRTABLE_LOCATIONS_TABLE"))

    names = {
        r["id"]: str(r.get("fields", {}).get("מיקום", "")).strip()
        for r in locations
    }
    order_ids = {r["id"] for r in orders}
    pallet_map = defaultdict(list)
    for pallet in pallets:
        for oid in pallet.get("fields", {}).get("הזמנה", []) or []:
            if oid in order_ids:
                pallet_map[oid].append(pallet)

    output = []
    for order in orders:
        fields = order.get("fields", {})
        expected = int(fields.get("כמות משטחים") or 0)
        loaded = 0
        remaining = 0
        loc_count = Counter()
        exceptions = []
        for pallet in pallet_map[order["id"]]:
            pf = pallet.get("fields", {})
            status = pf.get("סטטוס")
            if status == "הועמס":
                loaded += 1
            elif status == "במיקום":
                remaining += 1
                location_ids = pf.get("מיקום") or []
                if len(location_ids) != 1:
                    loc_count["ללא מיקום תקין — לבדיקה"] += 1
                else:
                    loc_count[names.get(location_ids[0]) or "מיקום לא מוכר — לבדיקה"] += 1
        
        # בדיקת מצב המשטחים של ההזמנה
        pallet_records = pallet_map[order["id"]]
        order_status = fields.get("סטטוס", "")

        if expected > 0 and len(pallet_records) == 0:
            if order_status == "מלוקט":
                exceptions.append(
                    "לא נבדק — אין משטחים רשומים במיקומים"
                )
            else:
                exceptions.append(
                    "אין משטחים רשומים להזמנה — נדרשת בדיקה"
                )

        elif loaded > expected:
            exceptions.append(
                f"עודף {loaded - expected} משטחים"
            )

        elif loaded + remaining != expected:
            exceptions.append(
                "כמות המשטחים הרשומים אינה תואמת לצפי"
            )


        output.append({
            "order_id": order["id"],
            "order_number": fields.get("מספר הזמנה", ""),
            "customer": fields.get("שם לקוח", "") or "",
            "expected": expected,
            "loaded": loaded,
            "remaining": remaining,
            "locations": [
                {"location": name, "remaining": count}
                for name, count in sorted(loc_count.items())
            ],
            "has_exception": bool(exceptions),
            "exceptions": exceptions,
        })
    output.sort(key=lambda x: str(x["order_number"]))
    return {
        "success": True,
        "orders": output,
        "summary": {
            "orders": len(output),
            "expected": sum(row["expected"] for row in output),
            "loaded": sum(row["loaded"] for row in output),
            "remaining": sum(row["remaining"] for row in output),
        },
    }
