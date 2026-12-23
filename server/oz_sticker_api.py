import logging
import os
import re
import secrets
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)
from OzVeadarSticers import inspect_excel

logger = logging.getLogger(__name__)
ENDPOINT = "/api/products/create-pdfs-new"
PENDING_SECONDS = 15 * 60
TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")
GONE = "האישור כבר נוצל, בוטל או פג תוקפו. יש להעלות את הקובץ מחדש."


def _discard(folder: Path) -> None:
    # Claim the folder before removal. A concurrent approval can only win OR lose.
    to_delete = folder.with_name(f".discard-{uuid.uuid4().hex}")
    try:
        folder.rename(to_delete)
    except FileNotFoundError:
        return
    shutil.rmtree(to_delete, ignore_errors=True)


def _remove_expired(pending_root: Path) -> None:
    cutoff = time.time() - PENDING_SECONDS
    for path in pending_root.iterdir():
        if not TOKEN_PATTERN.fullmatch(path.name):
            continue
        try:
            if path.stat().st_mtime <= cutoff:
                _discard(path)
        except FileNotFoundError:
            pass  # Another worker has already handled this upload.


def _claim(pending_root: Path, token: str, work_root: Path) -> Path:
    if not TOKEN_PATTERN.fullmatch(token):
        raise HTTPException(400, "קוד האישור אינו תקין.")
    try:
        # Single filesystem rename, including with multiple Uvicorn workers.
        (pending_root / token).rename(work_root)
    except FileNotFoundError:
        raise HTTPException(410, GONE) from None

    if time.time() - work_root.stat().st_mtime >= PENDING_SECONDS:
        raise HTTPException(410, GONE)
    for suffix in (".xlsx", ".xls"):
        path = work_root / "excel" / f"input{suffix}"
        if path.is_file():
            return path
    raise HTTPException(410, GONE)


def _receive(upload: UploadFile, work_root: Path, pending_root: Path) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in (".xlsx", ".xls"):
        raise HTTPException(400, "יש להעלות קובץ Excel מסוג XLSX או XLS.")

    excel_dir = work_root / "excel"
    excel_dir.mkdir(parents=True, exist_ok=False)
    path = excel_dir / f"input{suffix}"
    with path.open("wb") as destination:
        shutil.copyfileobj(upload.file, destination, length=1024 * 1024)

    try:
        warning = inspect_excel(path).warning
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        logger.exception("Missing Excel reader")
        raise HTTPException(
            500, "לא ניתן לקרוא את הקובץ בשרת. יש לבדוק את התקנת ספריות Excel."
        ) from exc
    if not warning:
        return path

    # Publish only checked uploads. No job, no progress file, no PDF at this point.
    token = secrets.token_hex(32)
    os.utime(work_root, None)
    work_root.rename(pending_root / token)
    raise HTTPException(
        409,
        detail={"code": "confirmation_required", "message": warning, "token": token},
        headers={"Cache-Control": "no-store"},
    )


def oz_upload_router(
    *, storage: Path, create_job: Callable, run_job: Callable
) -> APIRouter:
    """Use the same persistent volume and job callbacks as the existing portal."""
    router = APIRouter()
    storage = Path(storage)
    pending_root = storage / "oz_pending"

    # A sync endpoint lets FastAPI run Excel and disk I/O off the event loop.
    @router.post(ENDPOINT)
    def create_product_pdfs_new(
        background_tasks: BackgroundTasks,
        excel_file: Annotated[UploadFile | None, File()] = None,
        confirmation_token: Annotated[str | None, Form()] = None,
    ):
        if (excel_file is None) == (confirmation_token is None):
            raise HTTPException(
                400, "יש לשלוח קובץ Excel או אישור עבור קובץ שכבר נבדק."
            )
        pending_root.mkdir(parents=True, exist_ok=True)
        _remove_expired(pending_root)
        work_root = storage / f"job_new_{uuid.uuid4()}"
        try:
            if excel_file is not None:
                path = _receive(excel_file, work_root, pending_root)
            else:
                path = _claim(pending_root, confirmation_token, work_root)
            output_dir = work_root / "output"
            output_dir.mkdir()
            job_id = create_job()
            background_tasks.add_task(
                run_job,
                job_id=job_id,
                excel_path=path,
                output_dir=output_dir,
                work_root=work_root,
            )
            return {"job_id": job_id}
        except Exception:
            # On 409, the folder has already moved to oz_pending. Never remove it here.
            if work_root.exists():
                shutil.rmtree(work_root, ignore_errors=True)
            raise

    @router.delete(ENDPOINT + "/pending/{token}", status_code=204)
    def cancel_product_upload(token: str):
        if not TOKEN_PATTERN.fullmatch(token):
            raise HTTPException(400, "קוד האישור אינו תקין.")
        _discard(pending_root / token)
        return Response(status_code=204)

    return router
