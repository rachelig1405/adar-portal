import os
import requests
from fastapi import FastAPI, HTTPException
from datetime import datetime, date, timedelta, timezone
from itertools import groupby

from urllib.parse import quote
from zoneinfo import ZoneInfo
AIRTABLE_TOKEN = os.getenv("AIRTABLE_TOKEN")
AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_ORDERS_TABLE = os.getenv("AIRTABLE_ORDERS_TABLE")
AIRTABLE_CUSTOMERS_TABLE = os.getenv("AIRTABLE_CUSTOMERS_TABLE")
AIRTABLE_AGENTS_TABLE = os.getenv("AIRTABLE_AGENTS_TABLE")
AIRTABLE_WORKERS_TABLE= os.getenv("AIRTABLE_WORKERS_TABLE")
AIRTABLE_WORKDAY_TABLE=os.getenv("AIRTABLE_WORKDAY_TABLE")
AIRTABLE_USERS_TABLE = os.getenv(
    "AIRTABLE_USERS_TABLE"
   
)
AIRTABLE_ATTENDANCE_TABLE=os.getenv("AIRTABLE_ATTENDANCE_TABLE")
AIRTABLE_CHAT_TABLE=os.getenv("AIRTABLE_CHAT_TABLE")
from Models import CustomerCreate,OrderCreate
def airtable_headers():
    return {
        "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        "Content-Type": "application/json",
    }
#קבלת כל רשומות טבלה מסוימת
def get_table_records(table_name: str, name_field: str):
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table_name}"
    response = requests.get(url, headers=airtable_headers())

    if response.status_code != 200:
        raise HTTPException(status_code=response.status_code, detail=response.text)

    return [
        {
            "id": record["id"],
            "name": record["fields"].get(name_field, "")
        }
        for record in response.json().get("records", [])
        if record.get("fields", {}).get(name_field)
    ]
#החזרת טבלה לקוחות
def get_customers():

    records = get_all_airtable_records(
        table_name=AIRTABLE_CUSTOMERS_TABLE,
        fields=[
            "מספר לקוח",
            "שם לקוח",
        ],
    )

    customers = []

    for record in records:
        fields = record.get("fields", {})

        customer_number = fields.get("מספר לקוח", "")
        customer_name = fields.get("שם לקוח", "")

        # אם השדה הוא Lookup ומתקבלת רשימה
        if isinstance(customer_number, list):
            customer_number = ", ".join(
                str(value) for value in customer_number
            )

        if isinstance(customer_name, list):
            customer_name = ", ".join(
                str(value) for value in customer_name
            )

        customers.append({
            "id": record["id"],
            "number": str(customer_number),
            "name": str(customer_name),
            "display": (
                f"{customer_number} - {customer_name}"
            ),
        })

    return customers
#יצירת לקוח חדש
def create_customer(customer:CustomerCreate):
    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{AIRTABLE_CUSTOMERS_TABLE}"
    )

    fields = {
        "שם לקוח": customer.customer_name,
        "סיגמנט": customer.segment,
        "מיקאסה": customer.mikasa,
    }

    if customer.customer_number:
        fields["מספר לקוח"] = customer.customer_number

    if customer.contact_name:
        fields["שם איש קשר"] = customer.contact_name

    if customer.phone:
        fields["טלפון"] = customer.phone

    if customer.address:
        fields["כתובת"] = customer.address

    if customer.city:
        fields["עיר"] = customer.city

    response = requests.post(
        url,
        headers=airtable_headers(),
        json={"fields": fields},
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    record = response.json()
    saved_fields = record.get("fields", {})

    customer_number = saved_fields.get("מספר לקוח", "")
    customer_name = saved_fields.get("שם לקוח", "")

    return {
        "id": record["id"],
        "number": customer_number,
        "name": customer_name,
        "display": f"{customer_number} - {customer_name}".strip(" -"),
    }
#יצירת הזמנה חדשה 
def create_order(order: OrderCreate):
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_ORDERS_TABLE}"

    fields = {
      "מספר הזמנה": order.order_number,
        "לקוח": [order.customer_id],
        "סטטוס": "לפני יצור"
    }
    existing_records = get_all_airtable_records(
            AIRTABLE_ORDERS_TABLE,
               filter_formula=(
            f'{{מספר הזמנה}}="{fields["מספר הזמנה"]}"'
        ),
        )
    if existing_records:
        raise HTTPException(
            status_code=409,
            detail=f'הזמנה מספר {fields["מספר הזמנה"]} כבר קיימת במערכת'
        )

    if order.agent_id:
      fields["סוכן"] = [order.agent_id]

    #if order.line:
    #  fields["קו אלי"] = {"name": order.line}

   # if order.agent_id:
   #     fields["סוכן"] = [{"id": order.agent_id}]

    if order.delivery_date:
        fields["תאריך אספקה"] = order.delivery_date

    if order.picking_rows is not None:
        fields["שורות ליקוט"] = order.picking_rows

    if order.line is not None:
        fields["קו הפצה"] = order.line

    if order.picking_rows_cardboard is not None:
        fields["שורות ליקוט לפי ארגזים"]=order.picking_rows_cardboard

    if order.delivery_notes:
        fields["הערות אספקה"] = order.delivery_notes

    if order.warehouse_notes:
        fields["הערות למחסן"] = order.warehouse_notes
    if order.cardboard:
        fields["מארזים"] = order.cardboard
        same_date_orders = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
        filter_formula=(
            f'IS_SAME('
            f'{{תאריך אספקה}}, '
            f'DATETIME_PARSE("{order.delivery_date}"), '
            f'"day"'
            f')'
        )
    )

        same_customers = [
        record
        for record in same_date_orders
        if order.customer_id in (
            record.get("fields", {}).get("לקוח") or []
        )
    ]

        if len(same_customers) > 0:
        # כאן המשך הקוד שלך
            total_customer_amount = sum(
            record.get("fields", {}).get("כמות משטחים משוערכת", 0) or 0
            for record in same_customers
            )
            total_amount= order.cardboard/36+ total_customer_amount 

    payload = {"fields": fields}

    response = requests.post(url, headers=airtable_headers(), json=payload)

    if response.status_code not in [200, 201]:
        raise HTTPException(status_code=response.status_code, detail=response.text)

    return {"success": True, "record": response.json(),"record_id": response.json()["id"]}
#החזרת כל הטבלה לפי פומרמולה
def get_all_airtable_records(
    table_name: str,
    *,
    filter_formula: str | None = None,
    fields: list[str] | None = None,
    view: str | None = None,
    sort: list[tuple[str, str]] | None = None,

):
    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}"
    )
    params = {}

    records = []
    offset = None

    while True:
        params = {
            "pageSize": 100,
        }

        if filter_formula:
            params["filterByFormula"] = filter_formula

        if fields:
            params["fields[]"] = fields

        if offset:
            params["offset"] = offset
        if view:
            params["view"] = view
        if sort:
            for i, (field, direction) in enumerate(sort):
                params[f"sort[{i}][field]"] = field
                params[f"sort[{i}][direction]"] = direction

        response = requests.get(
            url,
            headers=airtable_headers(),
            params=params,
            timeout=30,
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=response.text,
            )

        response_data = response.json()
        records.extend(response_data.get("records", []))

        offset = response_data.get("offset")

        if not offset:
            break

    return records
from fastapi import Query
#החזרת טבלת עובדים
def get_employees():
    records = get_all_airtable_records(
        AIRTABLE_WORKERS_TABLE
    )

    employees = []

    for record in records:
        fields = record.get("fields", {})

        employee_name = (
            fields.get("שם")
            or fields.get("עובד")
            or fields.get("שם")
            or ""
        )

        if not employee_name:
            continue

        employees.append({
            "id": record["id"],
            "name": str(employee_name),
        })

    return employees
#החזת טבלת הזמנות לפי סטטוס מסוים
def get_orders_filter_by_status(    status: str |None=None,action: int|None=None,user_id: str|None=None):
    if action==1:
         records = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
            filter_formula=(
        'AND('
            '{סטטוס} != "הועמס",'
            'OR('
                'AND('
                    'OR('
                        '{קו הפצה} = "סוסנא",'
                        '{קו הפצה} = "קו אלי ירשלים ",'
                        '{קו הפצה} = "קו אלי ברטעה"'
                    '),'
                       '{בצפי}=1'
                '),'
                'AND('
                    'OR('
                        '{קו הפצה} = "איסוף עצמי",'
                        '{קו הפצה} = "משאית שלנו"'
                    '),'
                    'IS_SAME({תאריך אספקה}, TODAY(), "day")'
                ')'
            ')'
        ')'
),
          sort= [
        ("יום עבודה", "asc"),
        ("תאריך אספקה", "asc"),
         ("לקוח","asc")
        ],
    )
    else :
        if action==3:
              records = get_all_airtable_records(
                    AIRTABLE_ORDERS_TABLE,
                    filter_formula=f'{{חשבונית}}=""',   sort= [ ("עדיפות", "desc"),
                           
                            ("תאריך אספקה", "asc"),("עדיפות קו הפצה", "asc"),("שורות ליקוט", "desc"),("לקוח","asc")
                            ],)
        else:
            
            if action == 2:

                # הזמן של לפני 2 דקות לפי השרת
                two_minutes_ago = (
                    datetime.now(timezone.utc)
                    - timedelta(minutes=2)
                )

                cutoff = two_minutes_ago.strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )

                formula = (
                    'AND('
                        f'{{סטטוס}}="{status}",'
                        '{שעת התחלה}!="",'
                        'DATETIME_DIFF('
                            f'DATETIME_PARSE("{cutoff}"),'
                            '{שעת התחלה},'
                            '"seconds"'
                        ')>=0'
                    ')'
                )

                print("STATUS:", status)
                print("CUTOFF:", cutoff)
                print("FORMULA:", formula)

                records = get_all_airtable_records(
                    AIRTABLE_ORDERS_TABLE,
                    filter_formula=formula,
                    sort=[
                        ("עדיפות", "desc"),
                        ("תאריך אספקה", "asc"),
                        ("עדיפות קו הפצה", "asc"),
                        ("שורות ליקוט", "desc"),
                        ("לקוח", "asc"),
                    ],
                )

                print(
                    "RECORDS BEFORE USER FILTER:",
                    len(records)
                )

                if user_id:
                    records = [
                        record
                        for record in records
                        if user_id in (
                            record
                            .get("fields", {})
                            .get("עובדים")
                            or []
                        )
                    ]

                print(
                    "RECORDS AFTER USER FILTER:",
                    len(records)
                )
            else:
                records = get_all_airtable_records(
                    AIRTABLE_ORDERS_TABLE,
                    filter_formula=f'{{סטטוס}}="{status}"',
                    sort=[
                        ("עדיפות", "desc"),
                        ("תאריך אספקה", "asc"),
                        ("עדיפות קו הפצה", "asc"),
                        ("שורות ליקוט", "desc"),
                        ("לקוח", "asc"),
                    ],
                )

                approval_order = {
                    "כן": 0,
                    "": 1,
                    "לא": 2,
                }

                def group_key(record):
                    fields = record.get("fields", {})
                    return (
                        fields.get("עדיפות"),
                        fields.get("תאריך אספקה"),
                        fields.get("עדיפות קו הפצה"),
                    )

                records = [
                    record
                    for _, group in groupby(records, key=group_key)
                    for record in sorted(
                        group,
                        key=lambda r: approval_order.get(
                            r.get("fields", {}).get("אישור אספקה") or "",
                            1
                        )
                    )
                ]
                                

     
        # בטבלת גיבוב ספירת הזמנות של אותו לקוח באותו תאריך אספקה
    same_customer_date_counts = {}
    all_record=get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
            filter_formula=(
                'OR('
                    'IS_SAME({תאריך אספקה}, TODAY(), "day"),'
                    'IS_AFTER({תאריך אספקה}, TODAY())'
                ')'
)
    )

  

    for record in all_record:
        fields = record.get("fields", {})

        customer = fields.get("שם לקוח", "")
        delivery_date = fields.get("תאריך אספקה", "")

        # אם שם הלקוח הוא Lookup
        if isinstance(customer, list):
            customer = ", ".join(
                str(value) for value in customer
            )

        customer = str(customer).strip()
        delivery_date = str(delivery_date).strip()

        if customer and delivery_date:
            key = (customer, delivery_date)

            same_customer_date_counts[key] = (
                same_customer_date_counts.get(key, 0) + 1
            )

   

    orders = []
  

    for record in records:
        fields = record.get("fields", {})

        order_number = str(
            fields.get("מספר הזמנה", "")
        )


        customer_name = fields.get("שם לקוח", "")
        amount= fields.get("כמות משטחים", 0)
        notes=fields.get("הערות למחסן", "")
        picking_lines = fields.get("שורות ליקוט", 0)
        segment = fields.get("סיגמנט", False)
        order_date=fields.get("תאריך אספקה", "")
        employee_id = (
    (fields.get("עובדים") or [""])[0]
)

        employee = fields.get("שם עובד", "")
        line=fields.get("קו הפצה", "")
        order_status=fields.get("סטטוס", "")

        if(order_status)=="בבדיקה":
            order_status="נבדק"
       

        else:
            if(order_status=="לפני יצור"):
                order_status="לא נבדק ולא עבר ליקוט"
            elif order_status=="בליקוט":
                order_status="לא נבדק, באמצע ליקוט"
            else:
                order_status="לא נבדק"
                





        # אם שם הלקוח הוא Lookup, לפעמים מתקבל מערך
        if isinstance(customer_name, list):
            customer_name = ", ".join(
                str(value) for value in customer_name
            )
        same_customer_date_count = same_customer_date_counts.get(
            (
                str(customer_name).strip(),
                str(order_date).strip()
            ),
            0
        )

        same_customer_date = (
             "יש הזמנה נוספת לאותו לקוח באותו תאריך אספקה נא לבדוק עם המשרד האם לאחד את המשטחים" 
            if same_customer_date_count > 1
            else ""
        )
        if isinstance(segment, list):
            segment = ", ".join(
                str(value) for value in segment
            )

        display = order_number

        if customer_name:
            display += f" - {customer_name}"

        
        if picking_lines:
             display += f"\nשורות ליקוט: {picking_lines}"
        if isinstance(segment, list):
            segment = segment[0] if segment else False
        is_segment = (
        segment is True
        or str(segment).strip().lower() == "true"
        )
        if is_segment:
             display += f"\nלקוח סיגמנט "
        
    
        if amount:
            display += f"\n{amount} משטחים"
        if order_date:
            display += f"\nתאריך אספקה: {order_date}"
        if line:
            display += f"\n{line}"
   
        
            


        orders.append({
            "id": record["id"],
            "order_number": order_number,
            "customer_name": customer_name,
            "display": display,
            "quantity": fields.get("כמות", 0),
            "notes": notes,
            "amount": amount,
            "line":line,
            "employee": employee,

            "picking_lines": picking_lines,
            "segment": segment,
            "order_status": order_status,
            "order_date":order_date,
            "same_customer_date":same_customer_date
            
        })

    return orders
#מציאת לקוח לפי מספר לקוח
def find_customer_record_id(
    customer_number: str
) -> str | None:

    records = get_all_airtable_records(
        AIRTABLE_CUSTOMERS_TABLE,
        filter_formula=(
            f'{{מספר לקוח}}="{customer_number}"'
        ),
    )

    if not records:
        return None

    return records[0].get("id")

  
#מציאת סוכן לפי מספר סוכן
def find_agent_record_id(
    agent_name: str,
) -> str | None:
    if not agent_name:
        return None
    agent_name = str(agent_name).strip()

    # מניעת שבירת נוסחת Airtable
    safe_agent_name = (
        agent_name
        .replace("\\", "\\\\")
        .replace('"', '\\"')
    )

    records = get_all_airtable_records(
        AIRTABLE_AGENTS_TABLE,
        filter_formula=(
            f'{{סוכן}}="{agent_name}"'
        ),
    )

    if not records:
        return None

    return records[0].get("id")
#מציאת רשומת יום עבוד לפי יום עבודה
def find_workday_record_id(workday:date):
    if not workday:
        return None
    records=get_all_airtable_records(
        AIRTABLE_WORKDAY_TABLE,
        filter_formula=(
            f'{{יום עבודה}}="{workday}"'
        ))
    if not records:
            return None

    return records[0].get("id")
 
def update_order_workflow(
    order_id: str,
    *,
    employee_id: str | None = None,
    status: str | None = None,
    start_time: bool = False,
    end_time: bool = False,
    extra_fields: dict | None = None,
    amount:float | None = None,
    notes: str | None = None,
    LoadingNotes: str | None = None,
    workday_id: str| None = None,
    invoice:str| None = None,
    break_minutes:int| None = None,
    cheked_by:str|None=None


):
    if not order_id.startswith("rec"):
        raise HTTPException(
            status_code=400,
            detail="מזהה ההזמנה אינו תקין",
        )

    fields = {}

    if employee_id:
        if not employee_id.startswith("rec"):
            raise HTTPException(
                status_code=400,
                detail="מזהה העובד אינו תקין",
            )

        fields["עובדים"] = [employee_id]

    if status:
        fields["סטטוס"] = status

    current_time = datetime.now(
        ZoneInfo("Asia/Jerusalem")
    ).isoformat()

    if start_time:
        fields["שעת התחלה"] = current_time
    
    if end_time:
        fields["שעת סיום"] = current_time

    if amount:
        fields["כמות משטחים"] = amount
    if extra_fields:
        fields.update(extra_fields)
    if notes:
        fields["הערות ליקוט"] = notes
    if LoadingNotes:
        fields["הערות העמסה"] = LoadingNotes
    if invoice:
        fields["חשבונית"] = invoice
    if break_minutes:
        fields["הפסקה"] = break_minutes
    if cheked_by:
        fields["בודק"] = cheked_by
    if workday_id:
        if not workday_id.startswith("rec"):
            raise HTTPException(
                status_code=400,
                detail="מזהה יום עבודה אינו תקין",
            )
        fields["יום עבודה"]=[workday_id]

        

    if not fields:
        raise HTTPException(
            status_code=400,
            detail="לא התקבלו שדות לעדכון",
        )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{AIRTABLE_ORDERS_TABLE}/{order_id}"
    )

    response = requests.patch(
        url,
        headers=airtable_headers(),
        json={
            "fields": fields,
            "typecast": True,
        },
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()
#העלת קובץ לטבלה הזמנות לרשומה קובץ/ תמונה
import base64
import mimetypes
from pathlib import Path
from urllib.parse import quote

import requests
import base64
import requests
from urllib.parse import quote
from fastapi import FastAPI, File, Form, UploadFile

def upload_file_to_airtable(
    record_id: str,
    file_name: str,
    content_type: str,
    file_bytes: bytes,
):
    # קידוד הקובץ ל-Base64
    encoded_file = base64.b64encode(file_bytes).decode("utf-8")

    # שם השדה מסוג Attachment באיירטייבל
    field_name = "תמונה/ צירוף קובץ"

    # קידוד שם השדה ל-URL
    encoded_field = quote(field_name, safe="")

    url = (
        f"https://content.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/"
        f"{record_id}/"
        f"{encoded_field}/uploadAttachment"
    )

    headers = {
        "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        "Content-Type": "application/json",
    }

    payload = {
        "contentType": content_type,
        "filename": file_name,
        "file": encoded_file,
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=60,
    )

    if not response.ok:
        raise Exception(
            f"שגיאה בהעלאת הקובץ:\n"
            f"{response.status_code}\n"
            f"{response.text}"
        )

    return response.json()
def get_order_by_record_id(record_id: str):
    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{AIRTABLE_ORDERS_TABLE}/{record_id}"
    )

    response = requests.get(
        url,
        headers=airtable_headers(),
        timeout=30,
    )

    if response.status_code != 200:
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()
#יצירת רשומה בטבלה ימי עבודה
def create_workday_record(workday_date: date):
    table_name = quote(
        AIRTABLE_WORKDAY_TABLE,
        safe="",
    )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}"
    )

    payload = {
        "fields": {
            "יום עבודה": workday_date.isoformat(),
        }
    }

    response = requests.post(
        url,
        headers=airtable_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()
#חיפוש שם משתמש בטבלת משתמשים
def get_airtable_user(username: str):
    if not AIRTABLE_TOKEN or not AIRTABLE_BASE_ID:
        raise RuntimeError(
            "חסרים משתני AIRTABLE_TOKEN או AIRTABLE_BASE_ID"
        )

    table_name = quote(
        AIRTABLE_WORKERS_TABLE,
        safe="",
    )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}"
    )

    safe_username = (
        username
        .replace("\\", "\\\\")
        .replace("'", "\\'")
    )

    formula = f"{{שם משתמש}}='{safe_username}'"
    print(formula)

    response = requests.get(
        url,
        headers={
            "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        },
        params={
            "filterByFormula": formula,
            "maxRecords": 1,
        },
        timeout=20,
    )

    if not response.ok:
        print("Airtable error:", response.text)
        raise RuntimeError(
            "שגיאה בקריאת המשתמשים מ-Airtable"
        )

    records = response.json().get("records", [])

    if not records:
        return None
    print("1")

    return records[0]
#פונקציה ליצירת הודעה
from urllib.parse import quote



def create_chat_message(user_id: str, message: str):
    message = str(message).strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="לא ניתן לשלוח הודעה ריקה",
        )

    table_name = quote(
        AIRTABLE_CHAT_TABLE,
        safe="",
    )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}"
    )

    payload = {
        "fields": {
            "הודעה": message,
            "שולח": [user_id],
        }
    }

    response = requests.post(
        url,
        headers=airtable_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()
#פונקתיה קבלת הודעה
def get_chat_messages(limit: int = 100):
    records = get_all_airtable_records(
        table_name=AIRTABLE_CHAT_TABLE,
        fields=[
            "הודעה",
            "שולח",
            "שם שולח",
            "תאריך יצירה",
        ],
        view="Grid view",
    )

    messages = []

    for record in records:
        fields = record.get("fields", {})

        sender_name = fields.get("שם שולח", "")

        if isinstance(sender_name, list):
            sender_name = (
                str(sender_name[0])
                if sender_name
                else ""
            )

        sender_ids = fields.get("שולח", [])

        if not isinstance(sender_ids, list):
            sender_ids = []

        messages.append({
            "id": record["id"],
            "message": str(
                fields.get("הודעה", "")
            ),
            "sender_id": (
                sender_ids[0]
                if sender_ids
                else None
            ),
            "sender_name": (
                str(sender_name)
                if sender_name
                else "עובד"
            ),
            "created_at": fields.get(
                "תאריך יצירה",
                record.get("createdTime", ""),
            ),
        })

    messages.sort(
        key=lambda item: item.get("created_at", "")
    )

    return messages[-limit:]
#בדיקה האם קיימת כבר הזמנה בליקוט לעובד
def employee_has_active_picking(
    employee_id: str,
    exclude_order_id: str | None = None,
) -> dict | None:
    records = get_all_airtable_records(
        table_name=AIRTABLE_ORDERS_TABLE,
        filter_formula='{סטטוס}="בליקוט"',
    )

    for record in records:
        if exclude_order_id and record.get("id") == exclude_order_id:
            continue

        fields = record.get("fields", {})
        workers = fields.get("עובדים") or []

        if not isinstance(workers, list):
            workers = [workers]

        if employee_id in workers:
            return {
                "id": record.get("id"),
                "order_number": str(
                    fields.get("מספר הזמנה", "")
                ),
                "customer_name": fields.get(
                    "שם לקוח",
                    "",
                ),
            }

    return None
from fastapi import HTTPException


def start_picking_order(
    order_id: str,
    employee_id: str,
):
    active_order = employee_has_active_picking(
        employee_id=employee_id,
        exclude_order_id=order_id,
    )

    if active_order:
        order_number = (
            active_order.get("order_number")
            or "ללא מספר"
        )

        raise HTTPException(
            status_code=409,
            detail=(
                "יש לך כבר הזמנה באמצע ליקוט: "
                f"{order_number}"
            ),
        )

    # מכאן ממשיכים לקוד הקיים שלך
    # שמעדכן את ההזמנה לסטטוס בליקוט
    # ומקשר אליה את העובד

 # שליפת כל המשתמשים לפי תפקיד
def get_airtable_users_by_role(role: str):
    if not AIRTABLE_TOKEN or not AIRTABLE_BASE_ID:
        raise RuntimeError(
            "חסרים משתני AIRTABLE_TOKEN או AIRTABLE_BASE_ID"
        )

    table_name = quote(
        AIRTABLE_WORKERS_TABLE,
        safe="",
    )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}"
    )

    safe_role = (
        role
        .replace("\\", "\\\\")
        .replace("'", "\\'")
    )

    formula = (
        f"AND({{תפקיד}}='{safe_role}', {{פעיל}}=TRUE())"
    )
    print(formula)

    response = requests.get(
        url,
        headers={
            "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        },
        params={
            "filterByFormula": formula,
        },
        timeout=20,
    )

    if not response.ok:
        print("Airtable error:", response.text)
        raise RuntimeError(
            "שגיאה בקריאת המשתמשים מ-Airtable"
        )

    return response.json().get("records", [])


# שליפת משתמש בודד לפי record id
def get_airtable_user_by_id(record_id: str):
    if not AIRTABLE_TOKEN or not AIRTABLE_BASE_ID:
        raise RuntimeError(
            "חסרים משתני AIRTABLE_TOKEN או AIRTABLE_BASE_ID"
        )

    table_name = quote(
        AIRTABLE_WORKERS_TABLE,
        safe="",
    )

    safe_record_id = quote(record_id, safe="")

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{table_name}/{safe_record_id}"
    )

    response = requests.get(
        url,
        headers={
            "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        },
        timeout=20,
    )

    if response.status_code == 404:
        return None

    if not response.ok:
        print("Airtable error:", response.text)
        raise RuntimeError(
            "שגיאה בקריאת המשתמש מ-Airtable"
        )

    return response.json()
#החתמת שעות
def get_today_attendance(employee_id: str):
    print("!!!!! NEW VERSION OF get_today_attendance IS RUNNING !!!!!", flush=True)

    records = get_all_airtable_records(AIRTABLE_ATTENDANCE_TABLE)
    print("!!!!! RECORDS COUNT:", len(records), flush=True)

    today_str = datetime.now(
        ZoneInfo("Asia/Jerusalem")
    ).date().isoformat()
    print("!!!!! TODAY STR:", today_str, flush=True)

    filtered = []
    for record in records:
        fields = record.get("fields", {})
        linked = fields.get("עובד") or []
        record_date = str(fields.get("תאריך", "")).strip()

        print(
            "DEBUG record:", record["id"],
            "linked:", linked,
            "date:", repr(record_date),
            flush=True,
        )

        if employee_id in linked and record_date == today_str:
            filtered.append(record)
            print(
                        "record selected",
                        record,
                        "start time: ",
                        fields.get("שעת כניסה"),
                        flush=True,
                    )
    

    return filtered[0] if filtered else None


def create_attendance_record(employee_id: str):
    now = datetime.now(ZoneInfo("Asia/Jerusalem"))

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{AIRTABLE_ATTENDANCE_TABLE}"
    )

    payload = {
        "fields": {
            "עובד": [employee_id],
            "תאריך": now.date().isoformat(),
            "שעת כניסה": now.isoformat(),
        }
    }

    response = requests.post(
        url,
        headers=airtable_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()


def update_attendance_clock_out(record_id: str):
    now = datetime.now(ZoneInfo("Asia/Jerusalem"))

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{AIRTABLE_ATTENDANCE_TABLE}/{record_id}"
    )

    payload = {
        "fields": {
            "שעת יציאה": now.isoformat(),
        }
    }

    response = requests.patch(
        url,
        headers=airtable_headers(),
        json=payload,
        timeout=30,
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=response.status_code,
            detail=response.text,
        )

    return response.json()
def get_record_by_id(table_name: str, record_id: str):
    if not AIRTABLE_TOKEN or not AIRTABLE_BASE_ID:
        raise RuntimeError(
            "חסרים משתני AIRTABLE_TOKEN או AIRTABLE_BASE_ID"
        )

    encoded_table = quote(table_name, safe="")
    encoded_record_id = quote(record_id, safe="")

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/{encoded_table}/{encoded_record_id}"
    )

    response = requests.get(
        url,
        headers={"Authorization": f"Bearer {AIRTABLE_TOKEN}"},
        timeout=20,
    )

    if response.status_code == 404:
        return None

    if not response.ok:
        print("Airtable error:", response.text)
        raise RuntimeError("שגיאה בקריאת הרשומה מ-Airtable")

    return response.json()