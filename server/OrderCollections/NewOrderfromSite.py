import os
import threading
from datetime import datetime, timezone
from uuid import UUID
import time
import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import os
import hmac
import math
from datetime import datetime

from fastapi import APIRouter, HTTPException, Header, Depends
from pydantic import BaseModel, Field

from Models import OrderCreate
from DB import (
    create_order,
    find_customer_record_id,
    find_agent_record_id,
    get_all_airtable_records,
)

router = APIRouter()


class OrderRequest(BaseModel):
    order_number: str = Field(min_length=1)
    customer_num: str = Field(min_length=1)
    agent_name: str | None = None
    delivery_date: str | None = None
    line: str | None = "סוסנא"
    delivery_notes: str | None = ""
    warehouse_notes: str | None = ""

    # כל איבר מייצג כמות ארגזים בשורת הזמנה
    picking_rows_cardboard: list[float] = Field(
        min_length=1,
        max_length=10000
    )


def verify_site_api_key(
    x_api_key: str | None = Header(default=None)
):
    expected = os.getenv("SITE_ORDERS_API_KEY")

    if not expected:
        raise HTTPException(
            status_code=500,
            detail="לא הוגדר מפתח API באתר השרת"
        )

    if not x_api_key or not hmac.compare_digest(
        x_api_key, expected
    ):
        raise HTTPException(
            status_code=401,
            detail="מפתח API אינו תקין"
        )


def normalize_delivery_date(value):
    if not value:
        return None

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(
                value.strip(), fmt
            ).date().isoformat()
        except ValueError:
            pass

    raise HTTPException(
        status_code=422,
        detail="תאריך אספקה אינו תקין"
    )


@router.post("/api/orders/new_order_from_site")
def new_order_from_site(
    data: OrderRequest,
    _auth=Depends(verify_site_api_key)
):
    # =========================================
    # 1. אימות נתונים בסיסיים
    # =========================================

    order_number = data.order_number.strip()
    customer_number = data.customer_num.strip()

    if not order_number or not customer_number and not delivery_date:
        raise HTTPException(
            400,
            "מספר הזמנה ומספר לקוח ותאריך אספקה הם שדות חובה "
        )

    # =========================================
    # 2. מניעת הזמנות כפולות
    # =========================================

    safe_order_number = (
        order_number
        .replace("\\", "\\\\")
        .replace('"', '\\"')
    )

    existing_orders = get_all_airtable_records(
        os.environ["AIRTABLE_ORDERS_TABLE"],
        filter_formula=(
            f'({{מספר הזמנה}} & "")="{safe_order_number}"'
        )
    )

    if existing_orders:
        raise HTTPException(
            status_code=409,
            detail=f"הזמנה {order_number} כבר קיימת"
        )

    # =========================================
    # 3. איתור לקוח
    # =========================================

    customer_id = find_customer_record_id(
        customer_number
    )

    if not customer_id:
        raise HTTPException(
            status_code=404,
            detail=f"לקוח {customer_number} לא נמצא"
        )

    # =========================================
    # 4. איתור סוכן
    # =========================================

    agent_id = None

    if data.agent_name and data.agent_name.strip():
        agent_id = find_agent_record_id(
            data.agent_name.strip()
        )

        if not agent_id:
            raise HTTPException(
                status_code=404,
                detail=f"סוכן {data.agent_name} לא נמצא"
            )

    # =========================================
    # 5. חישוב ארגזים ושורות ליקוט
    # =========================================

    quantities = data.picking_rows_cardboard

    if any(
        not math.isfinite(qty) or qty < 0
        for qty in quantities
    ):
        raise HTTPException(
            status_code=422,
            detail="כמויות הארגזים חייבות להיות תקינות ולא שליליות"
        )

    cardboard_total = sum(quantities)

    # שדה cardboard הקיים הוא Integer
    if not cardboard_total.is_integer():
        raise HTTPException(
            status_code=422,
            detail="סכום הארגזים חייב להיות מספר שלם"
        )

    cardboard = int(cardboard_total)
    picking_rows = len(quantities)

    weighted_rows = sum(
        qty / 4 if qty > 4 else 1
        for qty in quantities
    )

    # =========================================
    # 6. הכנת הזמנה לפי המודל הקיים
    # =========================================

    order = OrderCreate(
        order_number=order_number,
        customer_id=customer_id,
        agent_id=agent_id,
        delivery_date=normalize_delivery_date(
            data.delivery_date
        ),
        picking_rows=picking_rows,
        goes_with_us=None,
        line=data.line,
        delivery_notes=data.delivery_notes,
        warehouse_notes=data.warehouse_notes,
        cardboard=cardboard,
        picking_rows_cardboard=weighted_rows
    )

    # =========================================
    # 7. יצירת הזמנה ב-Airtable
    # =========================================

    record = create_order(order)

    # =========================================
    # 8. תוצאה
    # =========================================

    return {
        "success": True,
        "message": "ההזמנה נוצרה בהצלחה",
        "order_id": record.get("id"),
        "order_number": order_number,
        "cardboard": cardboard,
        "picking_rows": picking_rows,
        "picking_rows_cardboard": weighted_rows,
    }
