import os
from pathlib import Path
import requests

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel
from NewOrder import import_orders_excel
from fastapi import Query
from fastapi.responses import FileResponse
import shutil
import tempfile
from PrintQueue import find_next_order
import zipfile
from fastapi import BackgroundTasks
from pathlib import Path
from fastapi import Depends
from Auth import current_user, clear_user_cache,active_worker
from ImageExcelAPI import (
    router as image_excel_router,
    start_scheduler,
    begin_priority,
    end_priority,
)
from  OrderCollections.Check import router as pallet_check_router
from OrderCollections.NewOrderfromSite import router as new_order_from_site
env_path = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=env_path)
from CreateStickesr import process_excel
from OzVeadarSticers import process_excel as oz_process_excel
from Models import OrderCreate
from Models import PickingStart
from typing import Optional
from BrowserDownloader import router as browser_downloader_router
from InvoiceScan import router as inventory_scan_router
from Models import CustomerCreate, PickingEnd,WorkdayAssignmentRequest,LoginRequest,ChatMessageCreate
from NutstoreExcel import router as nutstore_router
from MissingFactoryReport import router as missing_report_router
from Containers import build_container_unloading_router
from Tasks import router as tasks_router
from Scans import (
    ScanRequest,
    create_loading_scan,
    get_loading_summary,
    get_today_open_loading,
    get_order_pallet_locations,
    router as forecast_locations_router
)
from DailyAreaScan import (
    router as daily_area_scan_router
)
from FinishLoading import (FinishLoadingRequest,
    finish_loading,get_loading_finish_preview)
#הגדרת נתיב לדיסק
import uuid
import traceback
#סשין
from fastapi import Request, Depends
from starlette.middleware.sessions import SessionMiddleware
PERSISTENT_STORAGE = Path("/var/data")
PERSISTENT_STORAGE.mkdir(parents=True, exist_ok=True)
AIRTABLE_TOKEN = os.getenv("AIRTABLE_TOKEN")
AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_ORDERS_TABLE = os.getenv("AIRTABLE_ORDERS_TABLE")
AIRTABLE_CUSTOMERS_TABLE = os.getenv("AIRTABLE_CUSTOMERS_TABLE")
AIRTABLE_AGENTS_TABLE = os.getenv("AIRTABLE_AGENTS_TABLE")
AIRTABLE_WORKERS_TABLE= os.getenv("AIRTABLE_WORKERS_TABLE")
AIRTABLE_USERS_TABLE = os.getenv(
    "AIRTABLE_USERS_TABLE"
)
AIRTABLE_ATTENDANCE_TABLE=os.getenv("AIRTABLE_ATTENDANCE_TABLE")
AIRTABLE_LOADINGS_TABLE = os.getenv(
    "AIRTABLE_LOADINGS_TABLE"
)
from DB import get_customers,airtable_headers
from DB import create_customer
from DB import get_table_records
from DB import get_employees,get_record_by_id
from DB import get_orders_filter_by_status,update_order_workflow,upload_file_to_airtable,create_order,get_airtable_user,create_chat_message,get_chat_messages,get_all_airtable_records,get_airtable_user_by_id,get_airtable_users_by_role,get_today_attendance,create_attendance_record,update_attendance_clock_out
from WorkdayAssignment import workday_assignment
from fastapi.responses import PlainTextResponse
from OrdersStickers import create_today_orders_zpl,create_order_label_zpl
from PrintQueue import (
    get_next_print_job,
    delete_print_job,
    mark_print_job_error,
)
from ForecastOrders import (
    router as forecast_orders_router
)

FRONTEND_URL = os.getenv(
    "FRONTEND_URL",
    "http://localhost:5173",
)
from requests import Response

from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.include_router(browser_downloader_router)
app.include_router(
    inventory_scan_router
)
app.include_router(
    forecast_orders_router
)
app.include_router(
    daily_area_scan_router
)

app.include_router(
    new_order_from_site
)
app.include_router(nutstore_router)
app.include_router(missing_report_router)
app.include_router(
    build_container_unloading_router()
)
app.include_router(tasks_router)
app.include_router(image_excel_router)
app.include_router(pallet_check_router)

app.include_router(forecast_locations_router)
# הפעלת מנהל התור בעת עליית השרת
@app.on_event("startup")
def startup_image_excel():
    start_scheduler()
#הגדרת סשין

SESSION_SECRET = os.environ["SESSION_SECRET_KEY"]
#הבקשות הקריטיות והדחופות בתור
CRITICAL_IMAGE_PRIORITY_PATHS = {
    "/api/orders/start-picking",
    "/api/orders/end-picking",
    "/api/orders/check",
    "/api/orders/loading",
    "/api/loading/scan",
    "/api/loading/start",
    "/api/loading/finish",
}
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="adar_session",
    max_age=8 * 60 * 60,
    same_site="none",
    https_only=True
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://adar-portal-dxrr.vercel.app",
    ],
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def prioritize_warehouse_operations(
    request: Request,
    call_next
):
    critical = (
        request.url.path
        in CRITICAL_IMAGE_PRIORITY_PATHS
    )

    if critical:
        begin_priority()

    try:
        return await call_next(request)

    finally:
        if critical:
            end_priority()



@app.get("/")
def home():
    return {"status": "server is running"}



@app.get("/api/customers")
def get_Customers():
    return get_customers()
 


@app.post("/api/customers")
def CreateCustomer(customer:CustomerCreate)  :
   return create_customer(customer=customer)  
    
@app.get("/api/agents")
def get_agents():
    return get_table_records(AIRTABLE_AGENTS_TABLE, "סוכן")





@app.post("/api/orders")
def CreateOrder(order:OrderCreate):
    return create_order(order=order)

@app.get("/api/employees")
def GetEmployes():
    return get_employees()


@app.get("/api/orders/filter_by_status")
def Get_orders_filter_by_status(status: str = Query(None, description="סטטוס ההזמנות"), action: Optional[int] = Query(None, description="פעולה"),
    user_id: Optional[str] = Query(None, description="מזהה המשתמש"),):
    return get_orders_filter_by_status(status=status,action=action,user_id=user_id)
   


from datetime import datetime, timezone

from zoneinfo import ZoneInfo

@app.patch("/api/orders/start-picking")
def start_picking(data: PickingStart):
    record = update_order_workflow(
        data.order_id,
        employee_id=data.employee_id,
        status="בליקוט", 
        start_time=True,
    )

    return {
        "success": True,
        "record": record,
    }




@app.patch("/api/orders/end-picking")
def end_picking(data: PickingEnd):
    record = update_order_workflow(
        data.order_id,
        status="מלוקט",
        end_time=True,
        amount=data.amount,
        notes=data.notes,
        invoice=data.invoice,
         break_minutes=data.break_minutes
    )
    #find_next_order()


    return {
        "success": True,
        "record": record,
    }
@app.patch("/api/orders/check")
def check_order(data: PickingEnd):
    record = update_order_workflow(
        data.order_id,
        status="בבדיקה",
        notes=data.notes,
        amount=data.amount,
        invoice=data.invoice,
       cheked_by=data.employee_id
        
    )

    return {
        "success": True,
        "record": record,
        
    }
class LoadingOrder(BaseModel):
    order_id: str
    notes: str | None = None
    amount: int | None = None


class LoadingRequest(BaseModel):
    orders: list[LoadingOrder]

@app.patch("/api/orders/loading")
def loading_orders(data: LoadingRequest):

    results = []

    for order in data.orders:

        record = update_order_workflow(
            order.order_id,
            status="הועמס",
            LoadingNotes=order.notes,
            amount=order.amount
        )

        results.append(record)

    return {
        "success": True,
        "updated": len(results),
        "results": results
    }
from fastapi import FastAPI, File, Form, UploadFile
@app.patch("/api/orders/upload-file")
async def upload_order_file(
    order_id: str = Form(...),
    file: UploadFile = File(...)
):
    file_bytes = await file.read()

    result = upload_file_to_airtable(
        record_id=order_id,
        file_name=file.filename,
        content_type=file.content_type,
        file_bytes=file_bytes,
    )

    return {
        "success": True,
        "result": result,
    }
from fastapi import File, UploadFile

@app.post("/api/orders/import-excel")
async def importOrdersFromExcel(
    file: UploadFile = File(...)
):
    return await import_orders_excel(file)
@app.post("/api/workday-assignment")
def assign_order_to_workday(
    request: WorkdayAssignmentRequest
):
    print(
        "===== WORKDAY ASSIGNMENT START =====",
        flush=True
    )
    print(
        "max_date:",
        request.max_date,
        "order_id:",
        request.order_id,
        flush=True
    )

    try:
        result = workday_assignment(
            max_date=request.max_date,
            order_id=request.order_id,
        )

        print(
            "WORKDAY RESULT:",
            result,
            flush=True
        )

        return result

    except HTTPException:
        raise

    except Exception as error:

        print(
            "===== WORKDAY ASSIGNMENT ERROR =====",
            flush=True
        )

        traceback.print_exc()

        print(
            "ERROR:",
            repr(error),
            flush=True
        )

        print(
            "====================================",
            flush=True
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )
#יצירת סטיקרים
import json
import uuid
from enum import Enum


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


# תיקייה לשמירת סטטוס ה-jobs על הדיסק במקום בזיכרון.
# חייבת להיות באותו נתיב זמני שהתהליכים כותבים אליו, כדי לא לבזבז עוד מקום.
'''
JOBS_DIR = Path(tempfile.gettempdir()) / "portal_adar_jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)
'''
JOBS_DIR = PERSISTENT_STORAGE / "jobs_status"
JOBS_DIR.mkdir(parents=True, exist_ok=True)
import time

#ניקוי הרצות ישנות
def cleanup_old_pdf_jobs(max_age_hours: int = 6):
    """
    מוחק עבודות PDF ישנות שלא הורדו.

    ברירת מחדל:
    כל job שגילו מעל 6 שעות נמחק.
    """

    now = time.time()
    max_age_seconds = max_age_hours * 60 * 60

    # מחיקת תיקיות job_* ישנות
    for path in PERSISTENT_STORAGE.glob("job_*"):
        try:
            if not path.is_dir():
                continue

            age_seconds = now - path.stat().st_mtime

            if age_seconds > max_age_seconds:
                print(
                    f"Deleting old PDF job: {path}",
                    flush=True,
                )

                shutil.rmtree(
                    path,
                    ignore_errors=True,
                )

        except Exception as error:
            print(
                f"Failed cleaning old job {path}: {error}",
                flush=True,
            )

    # מחיקת קבצי status ישנים
    if JOBS_DIR.exists():
        for status_file in JOBS_DIR.glob("*.json"):
            try:
                age_seconds = (
                    now - status_file.stat().st_mtime
                )

                if age_seconds > max_age_seconds:
                    status_file.unlink(
                        missing_ok=True
                    )

            except Exception as error:
                print(
                    f"Failed cleaning job status "
                    f"{status_file}: {error}",
                    flush=True,
                )

def _job_file(job_id: str) -> Path:
    return JOBS_DIR / f"{job_id}.json"


def create_pdf_job() -> str:
    job_id = str(uuid.uuid4())
    job_data = {
        "status": JobStatus.PENDING,
        "progress": 0,
        "total": 0,
        "zip_path": None,
        "error": None,
        "work_root": None,
    }
    _job_file(job_id).write_text(
        json.dumps(job_data, ensure_ascii=False),
        encoding="utf-8",
    )
    return job_id


def read_job(job_id: str) -> dict | None:
    path = _job_file(job_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def update_job(job_id: str, **updates):
    job_data = read_job(job_id) or {}
    job_data.update(updates)
    _job_file(job_id).write_text(
        json.dumps(job_data, ensure_ascii=False),
        encoding="utf-8",
    )

async def _run_pdfs_job(
    job_id: str,
    excel_path: Path,
    output_dir: Path,
    work_root: Path,
    processor,
):
    try:
        update_job(
            job_id,
            status=JobStatus.RUNNING,
            work_root=str(work_root),
            error=None,
        )

        def progress_callback(progress_index: int, total: int):
            update_job(
                job_id,
                progress=progress_index,
                total=total,
            )

        result = await processor(
            excel_path=str(excel_path),
            output_root=str(output_dir),
            progress_callback=progress_callback,
        )

        zip_path = result.get("zip_path")

        if not zip_path or not Path(zip_path).is_file():
            raise FileNotFoundError(
                "תהליך יצירת המדבקות הסתיים ללא קובץ ZIP תקין"
            )

        summary_lines = [
            "סיכום יצירת תיקי מוצר",
            "=" * 40,
            "",
            f"מוצרים שנוצרו: {result.get('created_products', 0)}",
            f"שורות לא תקינות: {result.get('invalid_rows', 0)}",
            f"שגיאות נתונים: {result.get('error_count', 0)}",
            f"שגיאות תיקיות ישנות: {result.get('old_folder_error_count', 0)}",
        ]

        summary_text = "\n".join(summary_lines)

        with zipfile.ZipFile(
            zip_path,
            mode="a",
            compression=zipfile.ZIP_DEFLATED,
        ) as zip_file:
            zip_file.writestr(
                "סיכום_תהליך.txt",
                summary_text.encode("utf-8-sig"),
            )

        update_job(
            job_id,
            zip_path=str(zip_path),
            status=JobStatus.DONE,
        )

    except Exception as error:
        update_job(
            job_id,
            status=JobStatus.FAILED,
            error=str(error),
        )
        shutil.rmtree(work_root, ignore_errors=True)


# ממשק קיים - המדבקות הישנות
async def run_create_pdfs_job(
    job_id: str,
    excel_path: Path,
    output_dir: Path,
    work_root: Path,
):
    await _run_pdfs_job(
        job_id,
        excel_path,
        output_dir,
        work_root,
        processor=process_excel,
    )


# ממשק חדש - המדבקות החדשות
async def run_create_pdfs_new_job(
    job_id: str,
    excel_path: Path,
    output_dir: Path,
    work_root: Path,
):
    await _run_pdfs_job(
        job_id,
        excel_path,
        output_dir,
        work_root,
        processor=oz_process_excel,
    )
    
    #יצירת סטיקרים - פותחת job ברקע ומחזירה מיידית job_id

@app.post("/api/products/create-pdfs")
async def create_product_pdfs(
    background_tasks: BackgroundTasks,
    excel_file: UploadFile = File(...),
):
    excel_name = excel_file.filename or ""

    if not excel_name.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(
            status_code=400,
            detail="יש להעלות קובץ Excel מסוג XLSX או XLS.",
        )

    # במקום tempfile.mkdtemp() (שכותב ל-/tmp, מוגבל ל-2GB) -
    # יוצרים תיקייה בתוך הדיסק הקבוע (10GB)
    work_root = PERSISTENT_STORAGE / f"job_{uuid.uuid4()}"
    work_root.mkdir(parents=True, exist_ok=True)

    excel_dir = work_root / "excel"
    output_dir = work_root / "output"

    excel_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_excel_name = Path(excel_name).name
    excel_path = excel_dir / safe_excel_name

    with excel_path.open("wb") as destination:
        while chunk := await excel_file.read(1024 * 1024):
            destination.write(chunk)

    job_id = create_pdf_job()

    background_tasks.add_task(
        run_create_pdfs_job,
        job_id=job_id,
        excel_path=excel_path,
        output_dir=output_dir,
        work_root=work_root,
    )

    return {"job_id": job_id}


#בדיקת סטטוס יצירת הסטיקרים
@app.get("/api/products/create-pdfs/status/{job_id}")
def get_create_pdfs_status(job_id: str):
    job = read_job(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Job לא נמצא")

    response = {
        "status": job["status"],
        "progress": job["progress"],
        "total": job["total"],
    }

    if job["status"] == JobStatus.FAILED:
        response["error"] = job["error"]

    return response

'''
#הורדת קובץ ה-ZIP המוכן
@app.get("/api/products/create-pdfs/download/{job_id}")
def download_create_pdfs_zip(job_id: str):
    job = read_job(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Job לא נמצא")

    if job["status"] != JobStatus.DONE:
        raise HTTPException(status_code=409, detail="הקובץ עדיין לא מוכן")

    zip_path = job["zip_path"]

    if not zip_path or not Path(zip_path).exists():
        raise HTTPException(status_code=404, detail="קובץ ה-ZIP לא נמצא")

    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename="product_pdfs.zip",
    )
 '''
@app.get("/api/products/create-pdfs/download/{job_id}")
def download_create_pdfs_zip(job_id: str, background_tasks: BackgroundTasks):
    job = read_job(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Job לא נמצא")

    if job["status"] != JobStatus.DONE:
        raise HTTPException(status_code=409, detail="הקובץ עדיין לא מוכן")

    zip_path = job["zip_path"]

    if not zip_path or not Path(zip_path).exists():
        raise HTTPException(status_code=404, detail="קובץ ה-ZIP לא נמצא")

    work_root = job.get("work_root")

    def cleanup_after_download():
        if work_root and Path(work_root).exists():
            shutil.rmtree(work_root, ignore_errors=True)

        _job_file(job_id).unlink(missing_ok=True)

    background_tasks.add_task(cleanup_after_download)

    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename="product_pdfs.zip",
        background=background_tasks,
    )
@app.post("/api/login")
def login(data: LoginRequest,request: Request):
    username = data.username.strip()
    password = data.password.strip()
    if not username or not password:
        raise HTTPException(
            status_code=400,
            detail="יש להזין שם משתמש וסיסמה",
        )
    try:
        user_record = get_airtable_user(username)
    except Exception as error:
        print("Login error:", error)
        raise HTTPException(
            status_code=500,
            detail="שגיאה בחיבור לשרת",
        )
    if not user_record:
        raise HTTPException(
            status_code=401,
            detail="שם המשתמש או הסיסמה שגויים",
        )
    fields = user_record.get("fields", {})
    saved_password = str(
        fields.get("סיסמא", "")
    ).strip()
    if saved_password != password:
        raise HTTPException(
            status_code=401,
            detail="שם המשתמש או הסיסמה שגויים",
        )
    if not fields.get("פעיל", False):
        raise HTTPException(
            status_code=403,
            detail="המשתמש אינו פעיל",
        )
    request.session.clear()

    request.session["worker_id"] = user_record["id"]
    return {
        "success": True,
        "user": {
            "username": fields.get("שם משתמש", ""),
            "name": fields.get("שם", ""),
            "role": fields.get("תפקיד", ""),
            "id": user_record["id"]
        },
    }
#הדפסת מדבקות להזמנות להיום
@app.get(
    "/api/labels/today",
    response_class=PlainTextResponse,
)
def print_today_labels():
    return create_today_orders_zpl()
@app.get("/api/chat/messages")
def api_get_chat_messages(
    limit: int = Query(100, ge=1, le=200),
):
    return get_chat_messages(limit=limit)
@app.post("/api/chat/messages")
def api_create_chat_message(
    data: ChatMessageCreate,
):
    created_record = create_chat_message(
        user_id=data.user_id,
        message=data.message,
    )
    return {
        "success": True,
        "id": created_record["id"],
        "message": "ההודעה נשלחה בהצלחה",
    }
#הדפסת מדבקות לפי מספר הזמנה
@app.get("/api/labels/order/{order_number}")
def get_order_label(order_number: str):
    records = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
        filter_formula=f'{{מספר הזמנה}}="{order_number}"'
    )
    if not records:
        raise HTTPException(
            status_code=404,
            detail="הזמנה לא נמצאה",
        )
    order = records[0]
    
    zpl=create_order_label_zpl(order),
       
    
#החזרת התאריכים החסומים
@app.get("/api/workdays/blocked-dates")
def get_blocked_workday_dates():

    records = get_all_airtable_records(
        table_name=AIRTABLE_WORKERS_TABLE,
        filter_formula='{מלא לגמרי}=TRUE',
        fields=[
            "תאריך ליקוט מינימלי",
            "מלא לגמרי",
        ],
    )

    blocked_dates = []

    for record in records:
        fields = record.get("fields", {})

        blocked_date = fields.get(
            "תאריך ליקוט מינימלי"
        )

        if blocked_date:
            blocked_dates.append(
                str(blocked_date)[:10]
            )

    return {
        "blocked_dates": blocked_dates
    }
#נתוני ליקוט

@app.get("/api/dashboard/picking-summary")
def get_picking_summary(userId: str):

    records = get_all_airtable_records(
        AIRTABLE_ORDERS_TABLE,
     filter_formula=(
    'AND('
        'OR('
            'AND('
                '{בצפי}=1,'
                '{קו הפצה}="סוסנא"'
            '),'
            'AND('
                'IS_SAME({תאריך אספקה}, TODAY(), "day"),'
                '{קו הפצה}!="סוסנא"'
            ')'
        ')'
    ')'
),
        fields=[
            "שורות ליקוט",
            "סטטוס",
            "יום עבודה",
            "שעת התחלה",
            "בצפי"
        ],
    )
    records_today = get_all_airtable_records(
            AIRTABLE_WORKERS_TABLE,
         filter_formula=(
        
            '{סהכ שורות להיום}>0'
        
    ),
            fields=[
                "סהכ שורות להיום",
                
            ],
        )

    total_today = 0
    picked_today = 0
    all_piciking=0
    today_str = datetime.now(
    ZoneInfo("Asia/Jerusalem")
 ).date().isoformat()


    for rec in records_today:
        picked_today+=rec.get("fields", {}).get("סהכ שורות להיום")
    for record in records:
        fields = record.get("fields", {})

        picking_rows = int(
            fields.get("שורות ליקוט", 0) or 0
        )

        status = fields.get("סטטוס", "")

        # כל השורות שתוכננו להיום
        total_today += picking_rows
        start_time_raw = str(fields.get("שעת התחלה", ""))
        started_today = start_time_raw[:10] == today_str
       


        

        if status!="לפני יצור" and status!="בליקוט":
            all_piciking += picking_rows

    remaining_today = max(
                total_today - all_piciking,
                0
            )
    if not userId:
        raise HTTPException(status_code=400, detail="חסר מזהה עובד")

    try:
        userRecord= get_record_by_id(AIRTABLE_WORKERS_TABLE, userId)
        user_piciking_line=userRecord.get("fields", {}).get("סהכ שורות להיום")   
        user_avg=userRecord.get("fields", {}).get("ממוצע זמן ליקוט להיום") 
    except Exception as error:
        print("Picking summary error:", error)
        raise HTTPException(status_code=500, detail="שגיאה בשרת")
    return {
        "picked_today": picked_today,
        "remaining_today": remaining_today,
        "total_today": total_today,
        "user_piciking_line": user_piciking_line,
        "user_avg": user_avg,
        "all_piciking":all_piciking
    }
#החלפה מבירה בין משתמשים
class QuickLoginRequest(BaseModel):
    userId: str


@app.get("/api/users")
def list_users(role: str = None):
    if not role:
        raise HTTPException(
            status_code=400,
            detail="יש לציין role",
        )

    try:
        records = get_airtable_users_by_role(role)
    except RuntimeError as error:
        print("List users error:", error)
        raise HTTPException(
            status_code=500,
            detail="שגיאה בחיבור לשרת",
        )

    users = []
    for record in records:
        fields = record.get("fields", {})
        users.append({
            "id": record["id"],
            "name": fields.get("שם", ""),
        })

    return {"users": users}


@app.post("/api/quick-login")
def quick_login(data: QuickLoginRequest):
    user_id = data.userId.strip()

    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="חסר מזהה משתמש",
        )

    try:
        user_record = get_airtable_user_by_id(user_id)
    except RuntimeError as error:
        print("Quick login error:", error)
        raise HTTPException(
            status_code=500,
            detail="שגיאה בחיבור לשרת",
        )

    if not user_record:
        raise HTTPException(
            status_code=404,
            detail="משתמש לא נמצא",
        )

    fields = user_record.get("fields", {})

    # קריטי: הבדיקה חייבת לקרות בשרת, לא לסמוך על מה שהקליינט שולח
    if fields.get("תפקיד") != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="פעולה זו מותרת למחסנאים בלבד",
        )

    if not fields.get("פעיל", False):
        raise HTTPException(
            status_code=403,
            detail="המשתמש אינו פעיל",
        )

    return {
        "success": True,
        "user": {
            "username": fields.get("שם משתמש", ""),
            "name": fields.get("שם", ""),
            "role": fields.get("תפקיד", ""),
            "id": user_record["id"],
        },
    }
#החתמת שעות
class AttendanceRequest(BaseModel):
    userId: str


@app.get("/api/attendance/status")
def attendance_status(userId: str):
    if not userId:
        raise HTTPException(status_code=400, detail="חסר מזהה עובד")

    try:
        record = get_today_attendance(userId)
    except Exception as error:
        print("Attendance status error:", error)
        raise HTTPException(status_code=500, detail="שגיאה בשרת")

    if not record:
        return {"status": "not_clocked_in"}

    fields = record.get("fields", {})

    if fields.get("שעת יציאה"):
        return {"status": "clocked_out"}
    if fields.get("שעת כניסה"):

        return {"status": "clocked_in"}
    return {"status": "not_clocked_in"}


@app.post("/api/attendance/clock-in")
def clock_in(data: AttendanceRequest):
    user_id = data.userId.strip()

    if not user_id:
        raise HTTPException(status_code=400, detail="חסר מזהה עובד")

    # ולידציה: המשתמש חייב להיות warehouse
    user_record = get_airtable_user_by_id(user_id)

    if not user_record:
        raise HTTPException(status_code=404, detail="עובד לא נמצא")

    fields = user_record.get("fields", {})

    if fields.get("תפקיד") != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="החתמת שעון מותרת למחסנאים בלבד",
        )

    existing = get_today_attendance(user_id)

    if existing:
        raise HTTPException(
            status_code=409,
            detail="כבר בוצעה החתמת כניסה היום",
        )

    result = create_attendance_record(user_id)

    return {"success": True, "record": result}


@app.post("/api/attendance/clock-out")
def clock_out(data: AttendanceRequest):
    user_id = data.userId.strip()

    if not user_id:
        raise HTTPException(status_code=400, detail="חסר מזהה עובד")

    existing = get_today_attendance(user_id)

    if not existing:
        raise HTTPException(
            status_code=404,
            detail="לא נמצאה החתמת כניסה היום",
        )

    fields = existing.get("fields", {})

    if fields.get("שעת יציאה"):
        raise HTTPException(
            status_code=409,
            detail="כבר בוצעה החתמת יציאה היום",
        )

    result = update_attendance_clock_out(existing["id"])

    return {"success": True, "record": result}

@app.get("/api/loading/order-locations/{order_number}")
def loading_order_locations(
    order_number: str,
    request: Request
):
    active_worker(request)

    return get_order_pallet_locations(order_number)

#אנדפוינט לסריקה
@app.post("/api/loading/scan")
def ScanLoading(
    scan: ScanRequest
):
    return create_loading_scan(scan)
#סיכום הסריקה
@app.get("/api/loading/summary")
def loading_summary():
    return get_loading_summary()
@app.post("/api/loading/finish")
def finish_loading_api(
    request: FinishLoadingRequest
):
    return finish_loading(request)
@app.get("/api/loading/finish-preview")
def loading_finish_preview():
    return get_loading_finish_preview()    
# ==========================================
# API חדש - יצירת מדבקות MR ו-ST החדשות
# ==========================================

@app.post("/api/products/create-pdfs-new")
async def create_product_pdfs_new(
    background_tasks: BackgroundTasks,
    excel_file: UploadFile = File(...),
):
    excel_name = excel_file.filename or ""

    if not excel_name.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(
            status_code=400,
            detail="יש להעלות קובץ Excel מסוג XLSX או XLS.",
        )

    # תיקיית עבודה נפרדת לכל בקשה
    work_root = PERSISTENT_STORAGE / f"job_new_{uuid.uuid4()}"
    work_root.mkdir(parents=True, exist_ok=True)

    excel_dir = work_root / "excel"
    output_dir = work_root / "output"

    excel_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_excel_name = Path(excel_name).name
    excel_path = excel_dir / safe_excel_name

    # שמירת האקסל לדיסק הקבוע
    with excel_path.open("wb") as destination:
        while chunk := await excel_file.read(1024 * 1024):
            destination.write(chunk)

    job_id = create_pdf_job()

    # הפעלת מנגנון המדבקות החדש
    background_tasks.add_task(
        run_create_pdfs_new_job,
        job_id=job_id,
        excel_path=excel_path,
        output_dir=output_dir,
        work_root=work_root,
    )

    return {"job_id": job_id}


# ==========================================
# בדיקת סטטוס המדבקות החדשות
# ==========================================

@app.get("/api/products/create-pdfs-new/status/{job_id}")
def get_create_pdfs_new_status(job_id: str):
    job = read_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job לא נמצא"
        )

    response = {
        "status": job["status"],
        "progress": job["progress"],
        "total": job["total"],
    }

    if job["status"] == JobStatus.FAILED:
        response["error"] = job["error"]

    return response


# ==========================================
# הורדת ZIP של המדבקות החדשות
# ==========================================

@app.get("/api/products/create-pdfs-new/download/{job_id}")
def download_create_pdfs_new_zip(
    job_id: str,
    background_tasks: BackgroundTasks,
):
    job = read_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job לא נמצא"
        )

    if job["status"] != JobStatus.DONE:
        raise HTTPException(
            status_code=409,
            detail="הקובץ עדיין לא מוכן"
        )

    zip_path = job["zip_path"]

    if not zip_path or not Path(zip_path).exists():
        raise HTTPException(
            status_code=404,
            detail="קובץ ה-ZIP לא נמצא"
        )

    work_root = job.get("work_root")

    def cleanup_after_download():
        if work_root and Path(work_root).exists():
            shutil.rmtree(
                work_root,
                ignore_errors=True
            )

        _job_file(job_id).unlink(missing_ok=True)

    background_tasks.add_task(cleanup_after_download)

    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename="product_pdfs_new.zip",
        background=background_tasks,
    )
##חיפוש העמסה פתוחה
@app.get("/api/loading/current")
def current_loading():
    loading = get_today_open_loading()

    if not loading:
        return {
            "success": True,
            "open": False,
        }

    fields = loading.get(
        "fields",
        {}
    )

    return {
        "success": True,
        "open": True,
        "loading_id": loading["id"],
        "truck_number": fields.get(
            "מספר משאית",
            ""
        ),
    }
class StartLoadingRequest(BaseModel):
    worker_id: str

    truck_number: str
@app.post("/api/loading/start")
def start_loading(
    request: StartLoadingRequest
):
    existing = get_today_open_loading()

    # כבר קיימת העמסה פתוחה
    if existing:
        return {
            "success": True,
            "already_open": True,
            "loading_id": existing["id"],
        }

    truck_number = (
        request.truck_number
        or ""
    ).strip()

    if not truck_number:
        raise HTTPException(
            status_code=400,
            detail="יש להזין מספר משאית",
        )

    now = datetime.now(
        ZoneInfo("Asia/Jerusalem")
    )

    url = (
        f"https://api.airtable.com/v0/"
        f"{AIRTABLE_BASE_ID}/"
        f"{AIRTABLE_LOADINGS_TABLE}"
    )

    payload = {
        "fields": {
            "זמן": now.isoformat(),
            "סטטוס": "פתוחה",
            "מספר משאית": truck_number,

            # אם קיים אצלך שדה כזה:
            "נפתח על ידי": [
                request.worker_id
            ],
        }
    }

    response = requests.post(
        url,
        headers=airtable_headers(),
        json=payload,
    )

    response.raise_for_status()

    loading = response.json()

    return {
        "success": True,
        "loading_id": loading["id"],
        "truck_number": truck_number,
    }
#אנפוינט למציאת עבודת ההדפסה הבאה
class PrintErrorRequest(BaseModel):
    error: str


@app.get("/api/print-jobs/next")
def next_print_job():
    job = get_next_print_job()

    return {
        "success": True,
        "job": job,
    }


@app.delete(
    "/api/print-jobs/{record_id}"
)
def complete_print_job(
    record_id: str
):
    delete_print_job(
        record_id
    )

    return {
        "success": True
    }


@app.patch(
    "/api/print-jobs/{record_id}/error"
)
def print_job_error(
    record_id: str,
    request: PrintErrorRequest
):
    mark_print_job_error(
        record_id,
        request.error
    )

    return {
        "success": True
    }

@app.get("/api/auth/me")
def auth_me(request: Request):
    print(
        "AUTH DEBUG:",
        "cookie_exists=", "adar_session" in request.cookies,
        "session_keys=", list(request.session.keys()),
        flush=True
    )

    original = current_user(request)
    active = active_worker(request)
 

    return {
        "authenticated": True,
        "user": active,
        "original_user_id": original["id"],
        "quick_switch_active": (
            active["id"] != original["id"]
        )
    }



@app.post("/api/logout")
def logout(request: Request):
    user_id = request.session.get("worker_id")

    request.session.clear()

    if user_id:
        clear_user_cache(user_id)

    return {"success": True}

class SwitchWorkerRequest(BaseModel):
    worker_id: str


@app.post("/api/auth/switch-worker")
def switch_worker(
    data: SwitchWorkerRequest,
    request: Request
):
    # מזהה המשתמש שהתחבר במקור
    original_id = request.session.get("worker_id")

    if not original_id:
        raise HTTPException(
            status_code=401,
            detail="יש להתחבר לפורטל"
        )

    # בדיקת המשתמש המקורי
    original = current_user(request)

    # מעבר מהיר מותר רק לעמדת מחסנאי
    if original["role"] != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="מעבר מהיר מותר למחסנאים בלבד"
        )

    # איתור העובד שנבחר בטבלת העובדים
    selected = get_airtable_user_by_id(
        data.worker_id
    )

    if not selected:
        raise HTTPException(
            status_code=404,
            detail="העובד לא נמצא"
        )

    fields = selected.get("fields", {})

    if fields.get("פעיל") is not True:
        raise HTTPException(
            status_code=403,
            detail="העובד אינו פעיל"
        )

    selected_role = str(
        fields.get("תפקיד") or ""
    ).strip().lower()

    if selected_role != "warehouse":
        raise HTTPException(
            status_code=403,
            detail="אפשר לעבור רק למחסנאי"
        )

    # משנים רק את העובד הפעיל
    request.session["active_worker_id"] = selected["id"]

    return {
        "success": True,
        "user": {
            "id": selected["id"],
            "name": fields.get("שם", ""),
            "username": fields.get("שם משתמש", ""),
            "role": "warehouse"
        }
    }
