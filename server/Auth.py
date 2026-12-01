
import os
import time
import threading

from fastapi import Request, HTTPException, Depends
from DB import get_airtable_user_by_id

CACHE_TTL = 120  # שתי דקות

# מטמון הרשאות בזיכרון השרת
_user_cache = {}
_cache_lock = threading.RLock()


def clear_user_cache(user_id=None):
    """ניקוי המטמון בעת הצורך."""
    with _cache_lock:
        if user_id is None:
            _user_cache.clear()
        else:
            _user_cache.pop(user_id, None)


def load_user(user_id):
    """קריאת הרשאות מ-Airtable עם Cache."""
    now = time.monotonic()

    with _cache_lock:
        cached = _user_cache.get(user_id)

        if cached and now < cached["expires"]:
            return cached["user"]

    # אין רשומה תקפה במטמון
    try:
        record = get_airtable_user_by_id(user_id)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="לא ניתן לבדוק הרשאות כרגע"
        ) from exc

    if not record:
        raise HTTPException(
            status_code=401,
            detail="המשתמש אינו קיים"
        )

    fields = record.get("fields", {})

    if not fields.get("פעיל", False):
        raise HTTPException(
            status_code=403,
            detail="המשתמש אינו פעיל"
        )

    role = str(
        fields.get("תפקיד") or ""
    ).strip().lower()

    user = {
        "id": record["id"],
        "name": fields.get("שם", ""),
        "role": role
    }

    with _cache_lock:
        _user_cache[user_id] = {
            "user": user,
            "expires": time.monotonic() + CACHE_TTL
        }

    return user


def current_user(request: Request):
    """זיהוי משתמש מתוך Session חתום."""
    user_id = request.session.get("worker_id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="יש להתחבר לפורטל"
        )

    return load_user(user_id)

def active_worker(request: Request):
    # המשתמש המקורי חייב להיות מחובר ומאומת
    original = current_user(request)

    # אין מעבר פעיל: עובדים לפי המשתמש המקורי
    active_id = request.session.get("active_worker_id")

    if not active_id:
        return original

    # לא מאפשרים למנהל להשתמש במעבר עובד
    if original["role"] != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="מעבר עובד אינו מורשה"
        )

    # load_user משתמש ב-Cache של 2 דקות
    selected = load_user(active_id)

    if selected["role"] != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="המחסנאי שנבחר אינו מורשה"
        )

    return selected


def manager_only(
    user=Depends(current_user)
):
    """מתן גישה למנהלים בלבד."""
    manager_roles = {
        role.strip().lower()
        for role in os.getenv(
            "TASK_MANAGER_ROLES",
            "admin"
        ).split(",")
        if role.strip()
    }

    if user["role"] not in manager_roles:
        raise HTTPException(
            status_code=403,
            detail="אין הרשאת מנהל לפעולה"
        )

    return user
