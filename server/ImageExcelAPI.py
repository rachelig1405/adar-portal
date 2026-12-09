"""Router + durable single-job scheduler for images to Excel. Same Render Web Service."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Request
from fastapi.responses import FileResponse
from Auth import current_user

ROOT = Path(os.getenv('IMAGE_EXCEL_ROOT', '/var/data/images_excel'))
JOBS = ROOT / 'jobs'
JOBS.mkdir(parents=True, exist_ok=True)
PAUSE_FILE = ROOT / 'priority.pause'
ALLOWED = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff'}
MAX_IMAGES = 10000
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 5 * 1024 * 1024 * 1024  # capacity check remains mandatory
MIN_DISK_FREE = 1024 * 1024 * 1024
ALLOWED_ROLES = {'manager', 'admin', 'office', 'other'}
router = APIRouter(prefix='/api/images-excel', tags=['ImagesExcel'])
_lock = threading.RLock()
_job_thread = None
_active_priority = 0
_last_priority_end = 0.0
_upload_async_lock = asyncio.Lock()


def atomic_json(path, value):
    temp = path.with_name(path.name + '.tmp.' + str(os.getpid()) + '.' + uuid.uuid4().hex)
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, path)


def read_json(path):
    if not path.exists():
        raise HTTPException(404, 'העבודה לא נמצאה')
    return json.loads(path.read_text(encoding='utf-8'))


def jobdir(job_id):
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(400, 'מזהה עבודה לא תקין')
    return JOBS / job_id


def owner_job(job_id, user):
    path = jobdir(job_id)
    state = read_json(path / 'status.json')
    if state.get('owner_id') != user['id'] and user['role'] not in {'admin', 'manager'}:
        raise HTTPException(403, 'אין הרשאה לעבודה זו')
    return path, state


def authorized(user=Depends(current_user)):
    if str(user.get('role', '')).lower() not in ALLOWED_ROLES:
        raise HTTPException(403, 'אין הרשאה ליצירת קטלוג')
    return user


def disk_has_room(bytes_needed=0):
    return shutil.disk_usage(ROOT).free - bytes_needed > MIN_DISK_FREE


def list_queued():
    items = []
    for status_file in JOBS.glob('*/status.json'):
        try:
            state = json.loads(status_file.read_text(encoding='utf-8'))
            if state.get('status') == 'queued':
                items.append((state.get('created_at', 0), status_file.parent.name))
        except (OSError, ValueError):
            continue
    return [job_id for _, job_id in sorted(items)]


def cleanup_stale_jobs():
    # Retain outputs for 24h, abandoned uploads for 12h. Never remove active jobs.
    now = time.time()
    for status_file in JOBS.glob('*/status.json'):
        try:
            state = json.loads(status_file.read_text(encoding='utf-8'))
            status = state.get('status')
            expiry_hours = 12 if status == 'uploading' else 24
            if status not in {'uploading', 'done', 'failed'}:
                continue
            if now - float(state.get('created_at', now)) > expiry_hours * 3600:
                shutil.rmtree(status_file.parent, ignore_errors=True)
        except (OSError, ValueError):
            continue


def scheduler_loop():
    # flock ensures a single scheduler even during overlapping deploys sharing a disk.
    import fcntl
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'scheduler.lock').open('a+') as lockfile:
        try:
            fcntl.flock(lockfile.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # Restart interrupted jobs; their source files are still under /var/data.
        for status_file in JOBS.glob('*/status.json'):
            try:
                state = json.loads(status_file.read_text(encoding='utf-8'))
                if state.get('status') in ('processing', 'finalizing'):
                    state['status'] = 'queued'
                    atomic_json(status_file, state)
            except (OSError, ValueError):
                continue
        last_cleanup = 0
        while True:
            if time.monotonic() - last_cleanup > 300:
                cleanup_stale_jobs()
                last_cleanup = time.monotonic()
            with _lock:
                pending = list_queued()
                selected = pending[0] if pending else None
            if selected:
                status_path = JOBS / selected / 'status.json'
                with _lock:
                    try:
                        state = read_json(status_path)
                        if state['status'] != 'queued':
                            continue
                        state['status'] = 'processing'
                        atomic_json(status_path, state)
                    except Exception:
                        continue
                processor = Path(__file__).with_name('ImageExcelProcessor.py')
                env = {**os.environ, 'IMAGE_EXCEL_ROOT': str(ROOT)}
                child = subprocess.Popen([sys.executable, str(processor), selected], env=env, cwd=str(ROOT))
                exit_code = child.wait()
                with _lock:
                    try:
                        state = read_json(status_path)
                        if exit_code != 0 and state.get('status') not in ('failed', 'done'):
                            state.update(status='failed', error=f'עיבוד נכשל (קוד {exit_code})')
                            atomic_json(status_path, state)
                    except HTTPException:
                        pass
            else:
                time.sleep(0.5)


def start_scheduler():
    global _job_thread
    PAUSE_FILE.unlink(missing_ok=True)  # reset stale priority marker after process restart
    with _lock:
        if _job_thread is None or not _job_thread.is_alive():
            _job_thread = threading.Thread(target=scheduler_loop, name='image-excel-scheduler', daemon=True)
            _job_thread.start()


def begin_priority():
    global _active_priority
    with _lock:
        _active_priority += 1
        PAUSE_FILE.touch(exist_ok=True)


def end_priority():
    global _active_priority, _last_priority_end
    with _lock:
        _active_priority = max(0, _active_priority - 1)
        _last_priority_end = time.monotonic()
    # defer removal so repeated priority requests can hold off the processor.
    def release():
        with _lock:
            if _active_priority == 0 and time.monotonic() - _last_priority_end >= 0.8:
                PAUSE_FILE.unlink(missing_ok=True)
    timer = threading.Timer(0.85, release)
    timer.daemon = True
    timer.start()


@router.post('/jobs')
def create_job(user=Depends(authorized)):
    if not disk_has_room():
        raise HTTPException(507, 'אין מספיק מקום פנוי בדיסק')
    job_id = str(uuid.uuid4())
    d = JOBS / job_id
    (d / 'uploads').mkdir(parents=True)
    state = {'status': 'uploading', 'owner_id': user['id'], 'created_at': time.time(), 'count': 0, 'uploaded_bytes': 0, 'progress': 0, 'total': 0, 'error': None}
    atomic_json(d / 'status.json', state)
    atomic_json(d / 'files.json', [])
    return {'job_id': job_id}


@router.post('/jobs/{job_id}/files')
async def upload_files(job_id: str, files: list[UploadFile] = File(...), file_metadata: str = Form(...), user=Depends(authorized)):
    if len(files) > 20:
        raise HTTPException(400, 'ניתן להעלות עד 20 תמונות בבקשה')
    try:
        metadata = json.loads(file_metadata)
        if not isinstance(metadata, list) or len(metadata) != len(files):
            raise ValueError('metadata length mismatch')
        for item in metadata:
            if not isinstance(item, dict):
                raise ValueError('invalid metadata entry')
            stamp = item.get('last_modified_ms')
            if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
                raise ValueError('invalid lastModified')
            if stamp < 0 or stamp > (time.time() + 86400) * 1000:
                raise ValueError('lastModified out of range')
    except (ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(400, 'תאריך שינוי התמונות לא התקבל בצורה תקינה')
    async with _upload_async_lock:
        d, state = owner_job(job_id, user)
        if state['status'] != 'uploading':
            raise HTTPException(409, 'העבודה אינה במצב העלאה')
        current = read_json(d / 'files.json')
        if len(current) + len(files) > MAX_IMAGES:
            raise HTTPException(400, f'מותרות עד {MAX_IMAGES} תמונות לעבודה')
        batch = []
        added_bytes = 0
        try:
            for file, meta in zip(files, metadata):
                filename = Path((file.filename or '').replace('\\', '/')).name
                suffix = Path(filename).suffix.lower()
                if suffix not in ALLOWED:
                    raise HTTPException(400, f'סוג תמונה אינו נתמך: {filename}')
                stored_name = f'{uuid.uuid4().hex}{suffix}'
                target = d / 'uploads' / stored_name
                size = 0
                with target.open('wb') as fp:
                    while True:
                        chunk = await file.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_FILE_BYTES or state['uploaded_bytes'] + added_bytes + size > MAX_TOTAL_BYTES:
                            raise HTTPException(413, 'נפח התמונות גדול מהמותר')
                        if not disk_has_room(len(chunk)):
                            raise HTTPException(507, 'אין מספיק מקום פנוי בדיסק')
                        await asyncio.to_thread(fp.write, chunk)
                added_bytes += size
                batch.append({'original_name': filename, 'stored_name': stored_name, 'size': size, 'last_modified_ms': int(meta['last_modified_ms'])})
            current.extend(batch)
            atomic_json(d / 'files.json', current)
            state.update(count=len(current), uploaded_bytes=state['uploaded_bytes'] + added_bytes)
            atomic_json(d / 'status.json', state)
        except Exception:
            for entry in batch:
                (d / 'uploads' / entry['stored_name']).unlink(missing_ok=True)
            # Also discard any current partial upload from the failed request.
            if 'target' in locals():
                target.unlink(missing_ok=True)
            raise
    return {'uploaded': len(batch), 'total': state['count']}


@router.post('/jobs/{job_id}/start')
async def start_job(job_id: str, user=Depends(authorized)):
    async with _upload_async_lock:
        with _lock:
            d, state = owner_job(job_id, user)
            if state['status'] != 'uploading':
                raise HTTPException(409, 'העבודה כבר התחילה')
            if state['count'] == 0:
                raise HTTPException(400, 'לא הועלו תמונות')
            state['status'] = 'queued'
            atomic_json(d / 'status.json', state)
    return {'job_id': job_id, 'status': 'queued'}


@router.get('/jobs/{job_id}/status')
def job_status(job_id: str, user=Depends(authorized)):
    _, state = owner_job(job_id, user)
    result = {k: state.get(k) for k in ['status', 'count', 'progress', 'total', 'embedded', 'failed', 'duplicates_skipped', 'error']}
    result['paused'] = state.get('status') == 'processing' and PAUSE_FILE.exists()
    return result


@router.get('/jobs/{job_id}/download')
def download_job(job_id: str, user=Depends(authorized)):
    d, state = owner_job(job_id, user)
    if state['status'] != 'done':
        raise HTTPException(409, 'הקובץ עדיין לא מוכן')
    path = d / 'images_catalog.xlsx'
    if not path.is_file():
        raise HTTPException(404, 'קובץ ה־Excel אינו קיים')
    return FileResponse(path, filename='images_catalog.xlsx', media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
