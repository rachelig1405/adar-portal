"""Check-order pallet location recording. Does NOT change loading/Scans.py.

Requires Airtable tables with fields:
- Orders: כמות משטחים, סטטוס
- Locations: מיקום (primary text)
- Pallets: הזמנה (link), מיקום (link), סטטוס,
  עובד סורק (link), זמן סריקה (date/time),
  מזהה סריקה (text), מזהה פעולת בדיקה (text)
"""
import os
import threading
from datetime import datetime, timezone
from uuid import UUID
import time
import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from Auth import active_worker
from DB import airtable_headers, get_all_airtable_records, get_record_by_id, update_order_workflow
router = APIRouter(prefix="/api/pallet-check", tags=["Pallet Check"])
_ORDER_TABLE = os.environ.get("AIRTABLE_ORDERS_TABLE")
_LOCATION_TABLE = os.environ.get("AIRTABLE_LOCATIONS_TABLE")
_PALLET_TABLE = os.environ.get("AIRTABLE_ORDER_PALLETS_TABLE")
_BASE = os.environ.get("AIRTABLE_BASE_ID")
# Lock is scoped to one Uvicorn process. Multiple Render instances need distributed lock.
_CHECK_LOCK = threading.RLock()


class LocationScan(BaseModel):
    scan_id: str
    location_code: str = Field(min_length=1, max_length=160)
    scanned_at: datetime


class CompleteCheck(BaseModel):
    order_id: str
    check_id: str
    location_scans: list[LocationScan] = Field(min_length=1, max_length=250)
    confirm_pallet_change: bool = False
    amount: int | None = Field(default=None, ge=0)
    notes: str | None = None
    invoice: str | None = None


def _config():
    if not all((_BASE, _ORDER_TABLE, _LOCATION_TABLE, _PALLET_TABLE)):
        raise HTTPException(500, "חסרות הגדרות טבלאות Airtable למשטחים ולמיקומים")


def _uuid(value: str, title: str):
    try:
        UUID(value)
    except (ValueError, AttributeError):
        raise HTTPException(400, f"{title} אינו תקין")


def _order(order_id: str):
    try:
        record = get_record_by_id(_ORDER_TABLE, order_id)
    except Exception as e:
        raise HTTPException(502, f"קריאת ההזמנה נכשלה: {e}")
    if not record or not record.get("id"):
        raise HTTPException(404, "ההזמנה לא נמצאה")
    return record



def _pallets_for_check(check_id: str):

    formula = f'{{מזהה פעולת בדיקה}}="{check_id}"'

    print(
        "PALLET SEARCH FORMULA:",
        repr(formula),
        flush=True
    )

    records = get_all_airtable_records(
        _PALLET_TABLE,
        filter_formula=formula
    )

    print(
        "PALLET SEARCH RESULT:",
        len(records),
        flush=True
    )

    return records



def _create_pallet(fields: dict):
    response = requests.post(
        f"https://api.airtable.com/v0/{_BASE}/{_PALLET_TABLE}",
        headers=airtable_headers(), json={"fields": fields}, timeout=30,
    )
    if response.status_code not in (200, 201):
        raise HTTPException(502, f"שמירת משטח נכשלה: {response.text[:350]}")
    
    return response.json()


def _patch_order(order_id: str, fields: dict):
    response = requests.patch(
        f"https://api.airtable.com/v0/{_BASE}/{_ORDER_TABLE}/{order_id}",
        headers=airtable_headers(), json={"fields": fields}, timeout=30,
    )
    if response.status_code != 200:
        raise HTTPException(502, f"עדכון כמות המשטחים נכשל: {response.text[:350]}")


@router.get("/order/{order_id}/expected")
def expected_pallets(order_id: str, request: Request):
    active_worker(request)  # Authenticated, including active quick-switch identity.
    _config()
    fields = _order(order_id).get("fields", {})
    return {"expected": int(fields.get("כמות משטחים") or 0),
            "status": fields.get("סטטוס", "")}


@router.post("/complete")
def complete_check(data: CompleteCheck, request: Request):
    worker = active_worker(request)
    worker_id = worker["id"]
    _config()
    _uuid(data.check_id, "מזהה בדיקה")
    for scan in data.location_scans:
        _uuid(scan.scan_id, "מזהה סריקת בדיקה")
        if scan.scanned_at.tzinfo is None:
            raise HTTPException(400, "זמן סריקה חייב לכלול אזור זמן")
    scan_ids = [x.scan_id for x in data.location_scans]
    if len(set(scan_ids)) != len(scan_ids):
        raise HTTPException(400, "נמצאו מזהי סריקה כפולים")

    with _CHECK_LOCK:
        order = _order(data.order_id)
        fields = order.get("fields", {})
        current_status = fields.get("סטטוס", "")
        expected = int(fields.get("כמות משטחים") or 0)
        scanned = len(data.location_scans)
        existing = _pallets_for_check(data.check_id)
        existing_ids = set()
        for pallet in existing:
            pf = pallet.get("fields", {})
            if data.order_id not in (pf.get("הזמנה") or []):
                raise HTTPException(409, "מזהה הבדיקה כבר קשור להזמנה אחרת")
            existing_ids.add(pf.get("מזהה סריקת בדיקה"))
        if not existing and current_status != "מלוקט":
            raise HTTPException(409, "ההזמנה אינה במצב מלוקט או שכבר נבדקה")
        if current_status != "מלוקט" and not set(scan_ids).issubset(existing_ids):
            raise HTTPException(409, "הבדיקה כבר הושלמה; אי אפשר להוסיף לה משטחים")
        if scanned != expected and not data.confirm_pallet_change:
            raise HTTPException(409,
                f"נסרקו {scanned} משטחים, אך בהזמנה רשומים {expected}. נדרש אישור לשינוי.")

        locations = get_all_airtable_records(_LOCATION_TABLE)
        location_by_name = {}
        for loc in locations:
            name = str(loc.get("fields", {}).get("מיקום") or "").strip()
            if name:
                location_by_name[name] = loc["id"]
        unknown = sorted({s.location_code.strip() for s in data.location_scans
                          if s.location_code.strip() not in location_by_name})
        if unknown:
            raise HTTPException(400, "מיקום לא נמצא ב-Airtable: " + ", ".join(unknown))

        # Each scan ID is stable across retries. The rest are only missing records.
        for scan in data.location_scans:
            if scan.scan_id in existing_ids:
                continue
            created =_create_pallet({
                "הזמנה": [data.order_id],
                "מיקום": [location_by_name[scan.location_code.strip()]],
                "סטטוס": "במיקום",
                "עובד בודק": [worker_id],
                "זמן סריקת בדיקה": scan.scanned_at.isoformat(),
                "מזהה סריקת בדיקה": scan.scan_id,
                "מזהה פעולת בדיקה": data.check_id,
            })
            print(
            "PALLET CREATED:",
            "record_id=", created.get("id"),
            "check_id=", repr(
                created.get("fields", {}).get("מזהה פעולת בדיקה")
            ),
            "scan_id=", repr(
                created.get("fields", {}).get("מזהה סריקת בדיקה")
            ),
            flush=True
)
            

        
        # אימות שמירת המשטחים מול Airtable
        # נותנים למערכת זמן קצר להחזיר את הרשומות החדשות

        saved_ids = set()
        expected_ids = set(scan_ids)

        for attempt in range(8):

            saved = _pallets_for_check(data.check_id)

            saved_ids = {
                r.get("fields", {}).get("מזהה סריקה")
                for r in saved
            }

            missing_ids = expected_ids - saved_ids

            print(
                f"PALLET VERIFY | "
                f"attempt={attempt + 1}/8 | "
                f"expected={len(expected_ids)} | "
                f"found={len(expected_ids & saved_ids)} | "
                f"missing={len(missing_ids)}",
                flush=True
            )

            if not missing_ids:
                break

            if attempt < 7:
                time.sleep(0.5)

        if missing_ids:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"חלק מהמשטחים עדיין לא אומתו. "
                    f"חסרים באימות {len(missing_ids)} "
                    f"מתוך {len(expected_ids)} משטחים."
                )
            )

        if expected != scanned:
            _patch_order(data.order_id, {"כמות משטחים": scanned})

        # Existing order workflow, unchanged fields and status.
        if current_status == "מלוקט":
            update_order_workflow(
                data.order_id,
                status="בבדיקה",
                notes=data.notes,
                amount=data.amount,
                invoice=data.invoice,
                cheked_by=worker_id,
            )
        return {"success": True, "order_id": data.order_id,
                "pallets_recorded": scanned, "previous_expected": expected}
