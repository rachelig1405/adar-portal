"""ADAR Portal — phase 1: Airtable task requests, manager assignment and task lifecycle.

Requires a VERIFIED user identity injected by existing authentication middleware
into request.state.user. See README_HE.md for the exact integration contract.
This module deliberately fails closed without authentication.
"""
import os
import re
import base64
import logging
from datetime import datetime, timezone
from urllib.parse import quote
from typing import Literal
from Auth import current_user as session_current_user
from Auth import active_worker as session_active_worker

import requests
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tasks", tags=["Tasks"])
AIRTABLE_URL = "https://api.airtable.com/v0"
FILE_URL = "https://content.airtable.com/v0"
MAX_PHOTO = 10 * 1024 * 1024
MAX_ATTACHMENTS_PER_TASK = 10
RECORD_ID = re.compile(r"^rec[A-Za-z0-9]{10,}$")


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def config():
    names = ("AIRTABLE_TOKEN", "AIRTABLE_BASE_ID", "AIRTABLE_TASKS_TABLE",
             "AIRTABLE_TASK_ASSIGNMENTS_TABLE", "AIRTABLE_WORKERS_TABLE")
    d = {x: os.environ.get(x) for x in names}
    if not all(d.values()):
        raise HTTPException(503, "חסרות הגדרות Airtable למודול המשימות")
    return d


def is_record_id(value):
    return isinstance(value, str) and RECORD_ID.fullmatch(value) is not None


def airtable(method, table_env, record=None, fields=None, params=None):
    c = config()
    url = f"{AIRTABLE_URL}/{c['AIRTABLE_BASE_ID']}/{quote(c[table_env], safe='')}"
    if record:
        url += f"/{quote(record, safe='')}"
    try:
        res = requests.request(
            method, url,
            headers={"Authorization": f"Bearer {c['AIRTABLE_TOKEN']}", "Content-Type": "application/json"},
            json={"fields": fields} if fields is not None else None,
            params=params, timeout=30,
        )
    except requests.RequestException as exc:
        raise HTTPException(502, "שגיאת תקשורת עם Airtable") from exc
    
    if not res.ok:
        logger.error(
            "TASKS AIRTABLE ERROR | table=%s | method=%s | status=%s | response=%s",
            table_env,
            method,
            res.status_code,
            res.text[:1500]
        )

        raise HTTPException(
            status_code=502,
            detail=f"Airtable דחה בקשה ({res.status_code})"
        )

    return res.json()


def list_records(table_env, formula=None, sort=None):
    records = []
    offset = None

    params = {"pageSize": 100}

    # סינון אופציונלי
    if formula:
        params["filterByFormula"] = formula

    # מיון אופציונלי, אפשר לפי כמה שדות
    if sort:
        for i, item in enumerate(sort):
            field = item["field"]
            direction = item.get("direction", "asc")

            if direction not in ("asc", "desc"):
                raise ValueError("כיוון מיון לא תקין")

            params[f"sort[{i}][field]"] = field
            params[f"sort[{i}][direction]"] = direction

    while True:
        request_params = params.copy()

        if offset:
            request_params["offset"] = offset

        page = airtable(
            "GET",
            table_env,
            params=request_params
        )

        records.extend(page.get("records", []))
        offset = page.get("offset")

        if not offset:
            return records


def identity(user=Depends(session_current_user)):
    return {
        "id": user["id"],
        "role": user["role"]
    }

def worker_identity(user=Depends(session_active_worker)):
    return {
        "id": user["id"],
        "role": user["role"]
    }



def is_manager(me):
    manager_roles = {
        role.strip().lower()
        for role in os.getenv(
            "TASK_MANAGER_ROLES",
            "manager,admin"
        ).split(",")
        if role.strip()
    }

    return me["role"] in manager_roles


def require_manager(me):
    if not is_manager(me):
        raise HTTPException(
            status_code=403,
            detail="הפעולה מותרת למנהל בלבד"
        )



class TaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=3, max_length=5000)
    warehouse: str | None = Field(default=None, max_length=100)
    priority: Literal["רגילה", "גבוהה", "דחופה"] = "רגילה"
    photo_required_at_finish: bool = False


class AssignRequest(BaseModel):
    worker_ids: list[str] = Field(min_length=1, max_length=20)
    due_at: datetime | None = None
    start_due_at:datetime | None = None


@router.post("", status_code=201)
def create_task(body: TaskCreate, me=Depends(worker_identity)):
    manager = is_manager(me)
    fields = {
        "שם משימה": body.title.strip(),
        "תיאור משימה": body.description.strip(),
        "יוצר המשימה": [me["id"]],
        "עדיפות": body.priority,
        "סטטוס": "ממתינה לשיבוץ" if manager else "ממתינה לטיפול מנהל",
        "צילום בסיום חובה": body.photo_required_at_finish,
    }
    if body.warehouse:
        fields["מחסן"] = body.warehouse.strip()
    task = airtable("POST", "AIRTABLE_TASKS_TABLE", fields=fields)
    return {"id": task["id"], "status": fields["סטטוס"]}


@router.post("/{task_id}/photo", status_code=201)
async def add_opening_photo(task_id: str, file: UploadFile = File(...), me=Depends(worker_identity)):
    if not is_record_id(task_id):
        raise HTTPException(422, "מזהה המשימה אינו תקין")
    task = airtable("GET", "AIRTABLE_TASKS_TABLE", record=task_id)
    creator_ids = task.get("fields", {}).get("יוצר המשימה") or []
    if me["id"] not in creator_ids and not is_manager(me):
        raise HTTPException(403, "אין הרשאה להוסיף תמונה למשימה זו")
    if len(task.get("fields", {}).get("תמונות פתיחה") or []) >= MAX_ATTACHMENTS_PER_TASK:
        raise HTTPException(422, "המשימה הגיעה למספר התמונות המרבי")
    data = await file.read(MAX_PHOTO + 1)
    if not data or len(data) > MAX_PHOTO:
        raise HTTPException(413, "כל תמונה חייבת להיות בגודל של עד 10MB")
    if data.startswith(b"\xff\xd8\xff"):
        mime, ext = "image/jpeg", "jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, ext = "image/png", "png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime, ext = "image/webp", "webp"
    else:
        raise HTTPException(415, "נתמכות תמונות JPG, PNG, WEBP בלבד")
    c = config()
    url = f"{FILE_URL}/{c['AIRTABLE_BASE_ID']}/{task_id}/{quote('תמונות פתיחה', safe='')}/uploadAttachment"
    try:
        result = requests.post(url, headers={
            "Authorization": f"Bearer {c['AIRTABLE_TOKEN']}",
            "Content-Type": "application/json",
        }, json={
            "contentType": mime,
            "filename": f"task_{task_id}_{int(datetime.now(timezone.utc).timestamp() * 1000)}.{ext}",
            "file": base64.b64encode(data).decode("ascii"),
        }, timeout=90)
    except requests.RequestException as exc:
        raise HTTPException(502, "שגיאת תקשורת בהעלאת תמונה") from exc
    if not result.ok:
        raise HTTPException(502, f"שמירת תמונה ב־Airtable נכשלה ({result.status_code})")
    return {"success": True}



@router.get("/manager/inbox")
def manager_inbox(me=Depends(identity)):
    require_manager(me)

    rows = list_records("AIRTABLE_TASKS_TABLE")

    pending = []
    fixed = []

    for row in rows:
        fields = row.get("fields", {})
        item = {
            "id": row["id"],
            "fields": fields
        }

        if fields.get("תבנית קבועה") is True:
            fixed.append(item)

        elif fields.get("סטטוס") in {
            "ממתינה לטיפול מנהל",
            "ממתינה לשיבוץ"
        }:
            pending.append(item)

    return {
        "pending": pending,
        "fixed": fixed
    }


@router.post("/assignments/{assignment_id}/finish-photo")
async def upload_finish_photo(
    assignment_id: str,
    file: UploadFile = File(...),
    me=Depends(worker_identity)
):
    if not is_record_id(assignment_id):
        raise HTTPException(422, "מזהה שיבוץ אינו תקין")

    assignment = airtable(
        "GET",
        "AIRTABLE_TASK_ASSIGNMENTS_TABLE",
        record=assignment_id
    )

    fields = assignment.get("fields", {})

    # רק המחסנאי הפעיל שהמשימה שובצה אליו
    if me["id"] not in (fields.get("עובד מבצע") or []):
        raise HTTPException(403, "אין הרשאה להעלות תמונה למשימה")

    if fields.get("סטטוס ביצוע") != "בביצוע":
        raise HTTPException(
            409,
            "אפשר לצרף צילום סיום רק למשימה בביצוע"
        )

    existing = fields.get("תמונות סיום") or []

    if len(existing) >= 10:
        raise HTTPException(
            422,
            "ניתן לצרף עד 10 תמונות סיום"
        )

    content = await file.read(MAX_PHOTO + 1)

    if not content or len(content) > MAX_PHOTO:
        raise HTTPException(
            413,
            "יש לצרף תמונה בגודל עד 10MB"
        )

    if content.startswith(b"\xff\xd8\xff"):
        mime, ext = "image/jpeg", "jpg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, ext = "image/png", "png"
    elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        mime, ext = "image/webp", "webp"
    else:
        raise HTTPException(
            415,
            "נתמכות תמונות JPG, PNG או WEBP בלבד"
        )

    config_data = config()

    upload_url = (
        f"{FILE_URL}/{config_data['AIRTABLE_BASE_ID']}/"
        f"{assignment_id}/"
        f"{quote('תמונות סיום', safe='')}/uploadAttachment"
    )

    try:
        result = requests.post(
            upload_url,
            headers={
                "Authorization":
                    f"Bearer {config_data['AIRTABLE_TOKEN']}",
                "Content-Type": "application/json"
            },
            json={
                "contentType": mime,
                "filename": (
                    f"task_finish_{assignment_id}_"
                    f"{int(datetime.now(timezone.utc).timestamp() * 1000)}"
                    f".{ext}"
                ),
                "file": base64.b64encode(content).decode("ascii")
            },
            timeout=90
        )
    except requests.RequestException as exc:
        raise HTTPException(
            502,
            "שגיאת תקשורת בהעלאת תמונת הסיום"
        ) from exc

    if not result.ok:
        logger.error(
            "Task finish photo upload failed status=%s",
            result.status_code
        )
        raise HTTPException(
            502,
            f"שמירת תמונת הסיום נכשלה ({result.status_code})"
        )

    return {"success": True}


@router.get("/workers")
def task_workers(me=Depends(identity)):
    require_manager(me)

    all_workers = list_records("AIRTABLE_WORKERS_TABLE")

    result = []

    for record in all_workers:
        fields = record.get("fields", {})

        is_active = fields.get("פעיל") is True
        role = str(fields.get("תפקיד") or "").strip().lower()
        name = str(fields.get("שם") or "").strip()

        if is_active and role == "warehouse" and name:
            result.append({
                "id": record["id"],
                "name": name
            })

    return sorted(result, key=lambda x: x["name"])

@router.post("/{task_id}/assign")
def assign_task(task_id: str, body: AssignRequest, me=Depends(identity)):
    require_manager(me)
    if not is_record_id(task_id) or any(not is_record_id(x) for x in body.worker_ids):
        raise HTTPException(422, "מזהי רשומות אינם תקינים")
    if len(set(body.worker_ids)) != len(body.worker_ids):
        raise HTTPException(422, "עובד נבחר יותר מפעם אחת")
    task = airtable("GET", "AIRTABLE_TASKS_TABLE", record=task_id)
    task_fields = task.get("fields", {})
    is_fixed = task_fields.get("תבנית קבועה") is True

    if not is_fixed and task_fields.get("סטטוס") not in {
        "ממתינה לטיפול מנהל",
        "ממתינה לשיבוץ"
    }:
        raise HTTPException(
            409,
            "המשימה אינה ממתינה לשיבוץ"
        )
    workers = list_records("AIRTABLE_WORKERS_TABLE")
    active_ids = {r["id"] for r in workers if r.get("fields", {}).get("פעיל") is True}
    if not set(body.worker_ids).issubset(active_ids):
        raise HTTPException(422, "נבחר עובד שאינו פעיל או אינו קיים")
    
    # בדיקת שיבוצים קיימים כדי למנוע כפילויות
    existing_assignments = list_records(
        "AIRTABLE_TASK_ASSIGNMENTS_TABLE"
    )

    existing_by_worker = {}

    for row in existing_assignments:
        f = row.get("fields", {})

        if task_id in (f.get("משימה") or []):
            for worker_id in (f.get("עובד מבצע") or []):
                existing_by_worker[worker_id] = row["id"]

    assignment_ids = []

    for wid in body.worker_ids:

        fields = {
            "משימה": [task_id],
            "עובד מבצע": [wid],
            "משבץ": [me["id"]],
            "סטטוס ביצוע": "ממתינה לאישור",
        }

        # תאריך היעד שייך לטבלת שיבוצי משימות
        if body.due_at:
            fields["תאריך יעד"] = body.due_at.isoformat()
        if body.start_due_at:
                    fields["תאריך ושעת תחילת יעד"] = body.start_due_at.isoformat()

        existing_id = (
    None if is_fixed
    else existing_by_worker.get(wid)
)

        if existing_id:
            # שיבוץ קיים: עדכון יעד בלבד
            update_fields = {}

            if body.due_at:
                update_fields["תאריך יעד"] = body.due_at.isoformat()
            if body.start_due_at:
                fields["תאריך ושעת תחילת יעד"] = body.start_due_at.isoformat()

            if update_fields:
                airtable(
                    "PATCH",
                    "AIRTABLE_TASK_ASSIGNMENTS_TABLE",
                    record=existing_id,
                    fields=update_fields
                )

            assignment_ids.append(existing_id)

        else:
            # יצירת שיבוץ חדש
            rec = airtable(
                "POST",
                "AIRTABLE_TASK_ASSIGNMENTS_TABLE",
                fields=fields
            )

            assignment_ids.append(rec["id"])

    # רק לאחר השלמת כל השיבוצים
    # מעדכנים את סטטוס המשימה הראשית
    if not is_fixed:
        airtable(
            "PATCH",
            "AIRTABLE_TASKS_TABLE",
            record=task_id,
            fields={"סטטוס": "שובצה"}
        )

    return {
        "success": True,
        "status": "שובצה",
        "assignment_ids": assignment_ids
    }





@router.get("/my")
def my_tasks(me=Depends(worker_identity)):
    assignments = list_records(
        "AIRTABLE_TASK_ASSIGNMENTS_TABLE",  formula="{סטטוס ביצוע}!='הושלמה'",sort=[
        {"field": "מיון עדיפות", "direction": "asc"},
        {"field": "תאריך יעד", "direction": "asc"}
    ]
    )

    matching = [
        row for row in assignments
        if me["id"] in (
            row.get("fields", {}).get("עובד מבצע") or []
        )
    ]

    if not matching:
        return []

    tasks = list_records("AIRTABLE_TASKS_TABLE")

    task_by_id = {
        task["id"]: task.get("fields", {})
        for task in tasks
    }

    result = []

    for assignment in matching:
        fields = assignment.get("fields", {})
        task_ids = fields.get("משימה") or []
        task_id = task_ids[0] if task_ids else None

        task = task_by_id.get(task_id, {})
        print(
        "TASK PHOTO DEBUG:",
        "task_found:", task_id in task_by_id,
        "photo_count:", len(task.get("תמונות פתיחה") or []),
        "field_names:", list(task.keys()),
        flush=True
)

        result.append({
            "id": assignment["id"],
            "task_id": task_id,

            # פרטי המשימה
            "title": task.get("שם משימה", "משימה ללא שם"),
            "description": task.get("תיאור משימה", ""),
            "priority": task.get("עדיפות", ""),
            "warehouse": task.get("מחסן", ""),
            "execution_type": task.get("מזהה תהליך") or "regular",

            # תאריך היעד נלקח משיבוצי משימות
            "due_at": fields.get("תאריך יעד"),

            # תמונות הפתיחה מטבלת משימות
            "photos": task.get("תמונות פתיחה") or [],
            "photo_required_at_finish": (
    task.get("צילום בסיום חובה") is True
),
            "finish_photos": fields.get("תמונות סיום") or [],

            # פרטי השיבוץ
            "status": fields.get("סטטוס ביצוע", "לא ידוע"),
            "assigned_at": fields.get("תאריך שיבוץ"),
            "accepted_at": fields.get("שעת אישור")
                           or fields.get("תאריך אישור"),
            "started_at": fields.get("שעת התחלה")
                          or fields.get("תאריך התחלה"),
            "finished_at": fields.get("שעת סיום")
                           or fields.get("תאריך סיום")
        })

    return result



ACTION = {
    "accept": ("ממתינה לאישור", "אושרה", "שעת אישור"),
    "start": ("אושרה", "בביצוע", "שעת התחלה"),
    "finish": ("בביצוע", "הושלמה", "שעת סיום"),
}
class TaskFinishData(BaseModel):
    note: str = Field(default="", max_length=5000)

@router.post("/assignments/{assignment_id}/{action}")
def change_state(assignment_id: str, action: str, me=Depends(worker_identity),data: TaskFinishData | None = None,):
    if action not in ACTION or not is_record_id(assignment_id):
        raise HTTPException(404, "הפעולה אינה קיימת")
    row = airtable("GET", "AIRTABLE_TASK_ASSIGNMENTS_TABLE", record=assignment_id)
    f = row.get("fields", {})
    if me["id"] not in (f.get("עובד מבצע") or []):
        raise HTTPException(403, "אין הרשאה לעדכן שיבוץ זה")
    from_status, to_status, timestamp_field = ACTION[action]
    if f.get("סטטוס ביצוע") != from_status:
        raise HTTPException(409, "אי אפשר לבצע פעולה זו במצב הנוכחי")
    task_id = (f.get("משימה") or [None])[0]
    if action == "finish" and task_id:
        task = airtable(
            "GET",
            "AIRTABLE_TASKS_TABLE",
            record=task_id
        )

        photo_required = (
            task.get("fields", {}).get("צילום בסיום חובה") is True
        )

        finish_photos = f.get("תמונות סיום") or []

        if photo_required and not finish_photos:
            raise HTTPException(
                409,
            "חובה להעלות תמונת סיום לפני סגירת המשימה"
        )
    
    update_fields = {
        "סטטוס ביצוע": to_status,
        timestamp_field: now_utc()
    }

    if action == "finish":
        note = (data.note if data else "").strip()
        update_fields["הערת סיום"] = note

    airtable(
        "PATCH",
        "AIRTABLE_TASK_ASSIGNMENTS_TABLE",
        record=assignment_id,
        fields=update_fields
    )

    return {"success": True, "status": to_status}

@router.post("/{task_id}/reject")
def reject_task(
    task_id: str,
    me=Depends(identity)
):
    require_manager(me)

    if not is_record_id(task_id):
        raise HTTPException(
            status_code=422,
            detail="מזהה המשימה אינו תקין"
        )

    task = airtable(
        "GET",
        "AIRTABLE_TASKS_TABLE",
        record=task_id
    )

    status = task.get("fields", {}).get("סטטוס")

    if status not in {
        "ממתינה לטיפול מנהל",
        "ממתינה לשיבוץ"
    }:
        raise HTTPException(
            status_code=409,
            detail="ניתן לדחות רק בקשה שטרם שובצה"
        )

    airtable(
        "PATCH",
        "AIRTABLE_TASKS_TABLE",
        record=task_id,
        fields={
            "סטטוס": "נדחתה"
        }
    )

    return {
        "success": True,
        "status": "נדחתה"
    }
