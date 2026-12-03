"""Child process: compress supplied image files, write one Excel with in-cell images."""
import json
import os
import sys
import time
import traceback
from io import BytesIO
from pathlib import Path
import shutil
import xlsxwriter
from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(os.environ.get('IMAGE_EXCEL_ROOT', '/var/data/images_excel'))
Image.MAX_IMAGE_PIXELS = 50_000_000


def write_json_atomic(path, payload):
    temp = path.with_name(path.name + '.tmp.' + str(os.getpid()))
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, path)


def compress_image(path):
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode == 'P' and 'transparency' in img.info:
            img = img.convert('RGBA')
        if img.mode in ('RGBA', 'LA'):
            rgba = img.convert('RGBA')
            canvas = Image.new('RGB', rgba.size, 'white')
            canvas.paste(rgba, mask=rgba.getchannel('A'))
            img = canvas
        else:
            img = img.convert('RGB')
        img.thumbnail((300, 300), Image.Resampling.LANCZOS)
        b = BytesIO()
        img.save(b, format='JPEG', quality=85, optimize=True)
        b.seek(0)
        return b


def wait_if_priority_work():
    # Cooperative pause: between images, never in the middle of workbook.close().
    pause_path = ROOT / 'priority.pause'
    while pause_path.exists():
        time.sleep(0.25)


def main(job_id):
    if hasattr(os, 'nice'):
        os.nice(15)  # Lower CPU priority relative to API.
    job_dir = ROOT / 'jobs' / job_id
    status_file = job_dir / 'status.json'
    listing = job_dir / 'files.json'
    output_tmp = job_dir / 'catalog.partial.xlsx'
    output_final = job_dir / 'images_catalog.xlsx'
    state = json.loads(status_file.read_text(encoding='utf-8'))
    files = json.loads(listing.read_text(encoding='utf-8'))
    total = len(files)
    state.update(status='processing', total=total, progress=0, error=None)
    write_json_atomic(status_file, state)
    failed = []
    succeeded = 0
    workbook = None
    try:
        if not total:
            raise ValueError('לא הועלו תמונות')
        # in-memory image buffers must live until workbook.close(), but are small (300x300).
        buffers = []
        workbook = xlsxwriter.Workbook(str(output_tmp), {'constant_memory': True})
        worksheet = workbook.add_worksheet('Images')
        worksheet.right_to_left()
        header = workbook.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': 'white', 'align': 'center', 'valign': 'vcenter', 'border': 1})
        cell = workbook.add_format({'align': 'center', 'valign': 'vcenter', 'border': 1})
        photo_cell = workbook.add_format({'border': 1})
        worksheet.set_column('A:A', 20)
        worksheet.set_column('B:B', 24)
        worksheet.set_row(0, 28)
        worksheet.freeze_panes(1, 0)
        worksheet.write('A1', 'פריט', header)
        worksheet.write('B1', 'תמונה', header)
        row = 1
        for n, f in enumerate(files, 1):
            wait_if_priority_work()
            src = job_dir / 'uploads' / f['stored_name']
            try:
                data = compress_image(src)
                buffers.append(data)
                worksheet.set_row_pixels(row, 225)
                worksheet.write_string(row, 0, Path(f['original_name']).stem.split('_')[0], cell)
                worksheet.embed_image(row, 1, f"image_{n}.jpg", {'image_data': data, 'cell_format': photo_cell})
                succeeded += 1
                row += 1
            except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                failed.append({'name': f['original_name'], 'error': str(exc)[:250]})
            if n % 20 == 0 or n == total:
                state.update(progress=n, embedded=succeeded, failed=len(failed))
                write_json_atomic(status_file, state)
        if succeeded == 0:
            raise ValueError('לא נמצאו תמונות תקינות')
        worksheet.autofilter(0, 0, row - 1, 1)
        state['status'] = 'finalizing'
        write_json_atomic(status_file, state)
        workbook.close()
        workbook = None
        os.replace(output_tmp, output_final)
        if failed:
            (job_dir / 'errors.json').write_text(json.dumps(failed, ensure_ascii=False, indent=2), encoding='utf-8')
        state.update(status='done', progress=total, embedded=succeeded, failed=len(failed), result_file=output_final.name)
        write_json_atomic(status_file, state)
        uploads_dir = job_dir / "uploads"

        if uploads_dir.exists():
            shutil.rmtree(uploads_dir)
    except Exception as exc:
        state.update(status='failed', error=str(exc)[:1000])
        write_json_atomic(status_file, state)
        traceback.print_exc()
        raise
    finally:
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass


if __name__ == '__main__':
    main(sys.argv[1])
