"""OZ stickers. The upload route obtains approval before invoking process_excel."""

import asyncio
import base64
import platform
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from jinja2 import Template
from openpyxl import load_workbook
from playwright.async_api import async_playwright

COL_SKU = "CUSTOMER ITEM NO"
COL_PCS = "OUTER"
COL_BARCODE = "BARCODE"
COL_PHOTO = "PHOTO"
COL_NAME = "NAME"
LOGO_PATH = Path(__file__).parent / "ozveadar.jpeg"

BARCODE_WIDTH_MR_MM = 55.0
BARCODE_WIDTH_HTS_MM = 25.0
BARCODE_WIDTH_ST_MM = 28.0


OLD_PRODUCTS_ROOT_1 = Path(
    r"E:\Adar Shmuel 26 ltd Dropbox\tetroashvili shmuel\A תיק מוצר לכל המוצרים\0מוצרים ללא הזמנה"
)
OLD_PRODUCTS_ROOT_2 = Path(r"E:\OLD_PRODUCTS_2")
OLD_PRODUCTS_ROOT_3 = Path(
    r"E:\Adar Shmuel 26 ltd Dropbox\tetroashvili shmuel\A תיק מוצר לכל המוצרים\0מקטים שנבדקו"
)

OLD_PRODUCTS_ROOTS = [
    OLD_PRODUCTS_ROOT_1,
    OLD_PRODUCTS_ROOT_2,
    OLD_PRODUCTS_ROOT_3,
]


def get_zint_executable() -> str:
    if platform.system() == "Windows":
        return str(Path(__file__).parent / "zint-2.16.0" / "zint.exe")

    return "zint"


def val(row, col, default=""):
    value = row.get(col)
    if value is None or pd.isna(value):
        return default
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def clean_digits(value: str) -> str:
    return re.sub(r"[^0-9]", "", str(value or ""))


def safe_name(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(value).strip()).rstrip(". ")
    return value or "item"


def validate_product_row(row, excel_row_number: int) -> list[str]:
    """A missing barcode can be approved. A malformed nonempty value cannot."""
    errors = []
    sku = val(row, COL_SKU)
    if not sku:
        errors.append(f"שורה {excel_row_number} באקסל ללא מק״ט")
    identity = f"מק״ט {sku}" if sku else f"שורה {excel_row_number}"
    barcode = val(row, COL_BARCODE)
    if barcode:
        compact = barcode.replace(" ", "").replace("-", "")
        if not re.fullmatch(r"[0-9]+", compact):
            errors.append(f"{identity} – הברקוד מכיל תווים שאינם ספרות ({barcode})")
        elif len(compact) not in (12, 13):
            errors.append(f"{identity} – הברקוד חייב להכיל 12 או 13 ספרות ({compact})")
        else:
            # Full 12/13-digit symbols include the check digit. Reject a typo
            # here instead of letting Zint abort the ZIP for every other SKU.
            total = sum(
                int(d) * (3 if i % 2 else 1) for i, d in enumerate(reversed(compact))
            )
            if total % 10:
                errors.append(f"{identity} – ספרת הביקורת של הברקוד שגויה ({compact})")
    return errors


@dataclass
class CheckedProducts:
    df: pd.DataFrame
    indexes: list[int]
    errors: list[str]
    warning: str
    invalid_rows: int


def _missing_message(field: str, skus: list[str]) -> str:
    # Show only a few examples so a large file still fits on mobile.
    example = ", ".join(f"\u2066{sku[:45]}\u2069" for sku in skus[:5])
    verb = "חסר" if field == "ברקוד" else "חסרה"
    if len(skus) == 1:
        return f"למק״ט {example} {verb} {field}."
    suffix = " ועוד" if len(skus) > 5 else ""
    return f"ב־{len(skus)} שורות {verb} {field}. מק״טים לדוגמה – {example}{suffix}."


def inspect_excel(excel_path: Path) -> CheckedProducts:
    """Same first sheet and validation rules for the preview and the PDF job."""
    try:
        df = pd.read_excel(excel_path, sheet_name=0, dtype=str, keep_default_na=False)
    except ImportError as exc:
        raise RuntimeError("חסרה בשרת ספרייה לקריאת קובצי Excel.") from exc
    except Exception as exc:
        raise ValueError(
            "לא ניתן לקרוא את קובץ ה־Excel. יש לבדוק שהוא תקין ואינו מוגן בסיסמה."
        ) from exc

    df.columns = [
        " ".join(str(c).replace("\ufeff", "").split()).upper() for c in df.columns
    ]
    if any(
        list(df.columns).count(c) > 1 for c in (COL_SKU, COL_NAME, COL_PCS, COL_BARCODE)
    ):
        raise ValueError("יש כותרות עמודות כפולות באקסל. יש להשאיר עמודה אחת מכל סוג.")
    missing = [col for col in (COL_SKU, COL_NAME) if col not in df.columns]
    if missing:
        raise ValueError("בקובץ חסרות עמודות חובה – " + ", ".join(missing))

    optional = {COL_BARCODE: "ברקוד", COL_PCS: "כמות"}
    absent = [col for col in optional if col not in df.columns]
    blanks = {col: [] for col in optional if col not in absent}
    indexes, errors = [], []
    invalid_rows = 0
    for index, row in df.iterrows():
        if not any(pd.notna(item) and str(item).strip() for item in row):
            continue
        row_errors = validate_product_row(row, index + 2)
        if row_errors:
            invalid_rows += 1
            errors.extend(row_errors)
            continue
        indexes.append(index)
        for col, skus in blanks.items():
            if not val(row, col):
                skus.append(val(row, COL_SKU))

    if not indexes:
        raise ValueError("\n".join(["לא נמצאו שורות מוצר תקינות בקובץ.", *errors[:5]]))

    lines = []
    if len(absent) == 2:
        lines.append("חסרות בקובץ העמודות ברקוד וכמות (BARCODE ו־OUTER).")
    elif absent:
        col = absent[0]
        lines.append(f"חסרה בקובץ עמודת {optional[col]} ({col}).")
    for col, skus in blanks.items():
        if skus:
            lines.append(_missing_message(optional[col], skus))
    if lines:
        if errors:
            lines.append(
                "שורות עם מק״ט חסר או ברקוד שגוי יופיעו בדוח השגיאות ולא יודפסו."
            )
        if len(absent) == 2:
            lines.append("האם להמשיך ביצירת מדבקות מותאמות ללא ברקוד וללא כמות?")
        else:
            lines.append(
                "האם להמשיך ביצירת המדבקות? בכל מדבקה יודפסו רק הנתונים הקיימים."
            )
    return CheckedProducts(df, indexes, errors, "\n\n".join(lines), invalid_rows)


def write_validation_report(output_root: Path, errors: list[str]) -> Path:
    """
    יוצרת קובץ טקסט עם כל השגיאות.
    UTF-8-SIG מאפשר פתיחה תקינה בעברית גם בפנקס הרשימות של Windows.
    """

    report_path = output_root / "שגיאות_נתונים.txt"

    lines = [
        "דוח שגיאות בקובץ האקסל",
        "=" * 40,
        "",
        f"סה״כ שגיאות: {len(errors)}",
        "",
    ]

    lines.extend(errors)

    report_path.write_text("\n".join(lines), encoding="utf-8-sig")

    return report_path


def sticker_dimension_mm(row, column_name: str, default_mm: float) -> float:
    """
    קורא מידה מהאקסל במילימטרים.
    תומך גם בקבצים ישנים שבהם נכתב 6/4 במקום 60/40.
    """
    raw = val(row, column_name, "")

    if not raw:
        return default_mm

    try:
        number = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return default_mm

    if number <= 0:
        return default_mm

    # תאימות לאקסלים ישנים שנכתבו בסנטימטרים: 6×4, 8×4 וכו'.
    if number <= 20:
        number *= 10

    return number


def copy_old_sku_folder(
    sku: str,
    product_dir: Path,
    source_roots: list[Path] | None = None,
) -> tuple[bool, str]:
    """
    מחפשת תיקייה ישנה בשם המק"ט בשלוש תיקיות מקור, לפי הסדר.

    אם נמצאה:
    - מעתיקה אותה לתוך תיקיית המוצר החדשה.
    - משנה את שם התיקייה המועתקת ל:
          <SKU> ישן
    """

    clean_sku = safe_name(sku)

    if not clean_sku:
        return False, "לא הוזן מק״ט"

    roots = source_roots or OLD_PRODUCTS_ROOTS
    source_folder = None

    raw_sku = str(sku).strip()
    possible_folder_names = []

    if raw_sku:
        possible_folder_names.append(raw_sku)

    if clean_sku not in possible_folder_names:
        possible_folder_names.append(clean_sku)

    for root in roots:
        if not root.exists() or not root.is_dir():
            continue

        for folder_name in possible_folder_names:
            candidate = root / folder_name

            if candidate.exists() and candidate.is_dir():
                source_folder = candidate
                break

        if source_folder is not None:
            break

    if source_folder is None:
        searched_paths = ", ".join(str(path) for path in roots)

        return (
            False,
            (
                f"לא נמצאה תיקייה ישנה בשם המק״ט {sku}. "
                f"חיפוש בוצע בתיקיות: {searched_paths}"
            ),
        )

    destination_folder = product_dir / f"{clean_sku} ישן"

    # בריצה שנייה: אם התיקייה כבר קיימת, מדלגים ולא מוחקים
    if destination_folder.exists():
        return (True, f"תיקיית היעד כבר קיימת, לא הועתקה מחדש: {destination_folder}")

    shutil.copytree(
        source_folder,
        destination_folder,
    )

    return True, str(destination_folder)


def normalize_certificate_number(value: str) -> str:
    """מנקה מספר תעודה שמגיע מאקסל."""
    if value is None:
        return ""

    value = str(value).strip()

    value = value.removesuffix(".0")

    return value


def copy_certificate_pdf(
    certificate_folder: Path,
    certificate_number: str,
    product_dir: Path,
    sku: str,
) -> tuple[bool, str]:
    """
    מחפשת PDF ששמו זהה למספר התעודה,
    מעתיקה אותו לתיקיית המק"ט ומשנה את שמו ל:
    EN <SKU>.pdf
    """

    certificate_number = normalize_certificate_number(certificate_number)

    if not certificate_number:
        return False, "לא הוזן מספר תעודה"

    if not certificate_folder.exists():
        return False, f"תיקיית התעודות לא קיימת: {certificate_folder}"

    candidates = [
        certificate_folder / f"{certificate_number}.pdf",
        certificate_folder / f"{certificate_number}.PDF",
    ]

    source_pdf = next(
        (path for path in candidates if path.exists()),
        None,
    )

    if source_pdf is None:
        target_stem = certificate_number.casefold()

        for path in certificate_folder.iterdir():
            if (
                path.is_file()
                and path.suffix.casefold() == ".pdf"
                and path.stem.casefold() == target_stem
            ):
                source_pdf = path
                break

    if source_pdf is None:
        return False, f"לא נמצא PDF עבור תעודה {certificate_number}"

    destination_pdf = product_dir / f"EN {safe_name(sku)}.pdf"
    shutil.copy2(source_pdf, destination_pdf)

    return True, str(destination_pdf)


def local_file_to_data_uri(path_value: str) -> str:
    if not path_value:
        return ""

    path = Path(str(path_value).strip().strip('"'))
    if not path.exists():
        return ""

    ext = path.suffix.lower().replace(".", "")
    if ext == "jpg":
        ext = "jpeg"
    if ext not in ["png", "jpeg", "webp", "gif"]:
        ext = "png"

    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{data}"


def font_to_data_uri(filename):
    path = Path(__file__).resolve().parent / "Fonts" / filename

    if not path.is_file():
        raise FileNotFoundError(f"קובץ הגופן לא נמצא: {path}")

    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:font/ttf;base64,{encoded}"


def get_logo_data_uri():
    return local_file_to_data_uri(str(LOGO_PATH))


def barcode_url(barcode_value: str) -> str:
    """
    יוצר ברקוד EAN-13 באמצעות Zint ומחזיר Data URI מסוג SVG.
    עובד עם zint.exe ב-Windows ועם zint ב-Linux/Render.
    """
    digits = clean_digits(barcode_value)

    if len(digits) == 12:
        barcode_type = "UPCA"

    elif len(digits) == 13:
        barcode_type = "EANX"

    else:
        raise ValueError(f"הברקוד חייב להכיל 12 או 13 ספרות. התקבל: {digits}")

    # Parallel jobs must never delete each other's barcode files.
    with TemporaryDirectory(prefix="oz_barcode_") as folder:
        svg_path = Path(folder) / "barcode.svg"
        zint_exe = get_zint_executable()
        command = [
            str(zint_exe),
            f"--barcode={barcode_type}",
            f"--data={digits}",
            f"--output={svg_path}",
            "--height=63",
            "--guarddescent=5",
            "--textgap=1",
            "--quietzones",
            "--embedfont",
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"לא נמצא Zint להפעלה: {zint_exe}") from exc

        if result.returncode != 0:
            raise RuntimeError(
                "Zint נכשל ביצירת הברקוד:\n"
                f"פקודה: {' '.join(command)}\n"
                f"STDOUT: {result.stdout}\n"
                f"STDERR: {result.stderr}"
            )

        if not svg_path.exists():
            raise RuntimeError(f"Zint לא יצר את הקובץ: {svg_path}")

        encoded = base64.b64encode(svg_path.read_bytes()).decode("ascii")
        return f"data:image/svg+xml;base64,{encoded}"


async def html_to_pdf(html: str, output_pdf: Path, browser) -> None:
    """מייצר PDF מעמוד HTML באמצעות דפדפן Playwright קיים."""
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    page = await browser.new_page(device_scale_factor=1)

    try:
        await page.emulate_media(media="print")
        await page.set_content(html, wait_until="load")

        await page.evaluate("""
        async () => {
            if (document.fonts && document.fonts.ready) {
                await document.fonts.ready;
            }
            const images = Array.from(document.images);
            await Promise.all(images.map(async (img) => {
                if (img.complete) return;
                try { await img.decode(); } catch (error) {}
            }));
        }
        """)

        await page.evaluate("""
        () => {
            const MM_TO_PX = 96 / 25.4;
            const elements = document.querySelectorAll(".auto-fit-text");
            elements.forEach((element) => {
                const computed = window.getComputedStyle(element);
                let fontSizePx = parseFloat(computed.fontSize);
                const minimumMm = parseFloat(element.dataset.minFontMm || "1");
                const minimumPx = minimumMm * MM_TO_PX;
                const stepPx = 0.15;
                while (
                    element.scrollWidth > element.clientWidth + 0.25 &&
                    fontSizePx > minimumPx
                ) {
                    fontSizePx = Math.max(minimumPx, fontSizePx - stepPx);
                    element.style.fontSize = fontSizePx + "px";
                }
            });
        }
        """)

        await page.pdf(
            path=str(output_pdf),
            print_background=True,
            prefer_css_page_size=True,
            scale=1,
        )
    finally:
        await page.close()


def extract_excel_images_by_sku(excel_path: Path, output_folder: Path):
    # openpyxl only supports OOXML. Legacy XLS data is read by pandas and xlrd.
    if excel_path.suffix.lower() == ".xls":
        return {}
    wb = load_workbook(excel_path, data_only=True)
    try:
        ws = wb.worksheets[0]
        sku_column = next(
            (
                cell.column
                for cell in ws[1]
                if " ".join(str(cell.value).replace("\ufeff", "").split()).upper()
                == COL_SKU
            ),
            None,
        )
        image_map = {}
        if sku_column is None:
            return image_map
        for img in ws._images:
            anchor = getattr(img.anchor, "_from", None)
            if anchor is None or anchor.row == 0:
                continue
            value = ws.cell(row=anchor.row + 1, column=sku_column).value
            if value is None or not str(value).strip():
                continue
            sku = safe_name(val({COL_SKU: value}, COL_SKU))
            output_folder.mkdir(parents=True, exist_ok=True)
            img_path = output_folder / f"{sku}.jpeg"
            img_path.write_bytes(img._data())
            image_map[sku] = img_path
        return image_map
    finally:
        wb.close()


CARTON_HTML = """
<!DOCTYPE html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">

<style>
@page {
    size: 200mm 200mm;
    margin: 0;
}
@font-face {
    font-family: "GuttmanDrogolin";
    src: url("{{ font_drog_normal }}") format("truetype");
    font-weight: 400;
}

@font-face {
    font-family: "GuttmanDrogolin";
    src: url("{{ font_drog_bold }}") format("truetype");
    font-weight: 700;
}

* {
    box-sizing: border-box;
}

html, body {
    width: 200mm;
    height: 200mm;
    margin: 0;
    padding: 0;
    background: #fff;
    color: #222;
    font-family: Arial, sans-serif;
    overflow: hidden;
}

.sheet {
    position: relative;
    width: 200mm;
    height: 200mm;
}

/* לוגו עוז והדר – במרכז למעלה */

.reference-logo {
    position: absolute;
    top: 7mm;
    left: 50%;
    transform: translateX(-50%);
    width: 80mm;
    height: 70mm;
    object-fit: contain;
}

/* תיאור המוצר */

.description {

    position: absolute;
    top: 82mm;
    right: 18mm;
    left: 18mm;
    max-height: 37mm;
    text-align: right;
    direction: rtl;
    font-size: 11mm;
    line-height: 1.2;
    overflow: hidden;
    overflow-wrap: break-word;
}

/* מק"ט בצד ימין */

.sku {

    position: absolute;
    top: 137mm;
    right: 18mm;
    width: 82mm;
    text-align: right;
    direction: rtl;
    font-size: 10mm;
    white-space: nowrap;
}

/* אזור הברקוד בצד שמאל */

.barcode-area {
    position: absolute;
    top: 130mm;
    left: 13mm;
    width: 76mm;
    text-align: center;
    direction: ltr;
}

.mini-sku {
    font-family: "GuttmanDrogolin", serif;
    font-weight: 400;
    font-size: 4mm;
    line-height: 1.15;
    white-space: nowrap;
}

.mini-name {
    font-family: "GuttmanDrogolin", serif;
    font-weight: 400;
    font-size: 2.9mm;
    line-height: 1.15;
    direction: rtl;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    margin-top: 0.5mm;
    margin-bottom: 1mm;
}

.barcode {
    display: block;
    width: {{ barcode_width_mr }}mm;
    max-width: 100%;
    height: auto;
    margin: 0 auto;
}
/* כמות - מתחת למק"ט בצד ימין */
.quantity {

    position: absolute;
    top: 163mm;
    right: 18mm;
    width: 82mm;
    text-align: right;
    direction: rtl;
    font-size: 10mm;
    white-space: nowrap;
}
</style>
</head>

<body>
<div class="sheet">

    <!-- לוגו עוז והדר -->
    {% if logo %}
    <img
        class="reference-logo"
        src="{{ logo }}"
        alt="עוז והדר">
    {% endif %}

    <!-- שם הספר -->
    <div class="description">
        שם הספר: {{ name }}
    </div>

    <!-- מק"ט -->
    <div class="sku">
        מק״ט - {{ sku }}
    </div>
    {% if pcs %}
    <div class="quantity">
         כמות: {{ pcs }}
    </div>
    {% endif %}

    {% if barcode_url %}
    <!-- ברקוד -->
    <div class="barcode-area">

        <div class="mini-sku">
            {{ sku }}
        </div>

        <div class="mini-name">
            {{ name }}
        </div>

        <img
            class="barcode"
            src="{{ barcode_url }}"
            alt="Barcode">

    </div>
    {% endif %}

</div>
</body>
</html>
"""


WARNING_HTML = """

<!doctype html>
<html lang="he">
<head>
<meta charset="utf-8">
<style>
@page {
    size: {{width_warning}}mm {{height_warning}}mm;
    margin: 0;
}

@font-face {
    font-family: "GuttmanDrogolin";
    src: url("{{ font_drog_normal }}") format("truetype");
    font-weight: 400;
}

@font-face {
    font-family: "GuttmanDrogolin";
    src: url("{{ font_drog_bold }}") format("truetype");
    font-weight: 700;
}
* { box-sizing: border-box; }

html, body {
    width: {{width_warning}}mm;
    height: {{height_warning}}mm;
    margin: 0;
    font-family: Arial, sans-serif;
    background: white;
    overflow: hidden;
}

.label {
    width: 100%;
    height: 100%;
    text-align: center;
    padding: 1.1mm;
}

.sku {
    font-family: "GuttmanDrogolin", serif;
    font-weight: 400;
    font-size: 2.5mm;
    line-height: 1.15;
    white-space: nowrap;
}


.description {
    font-family: "GuttmanDrogolin", serif;
    font-weight: 400;
    direction: rtl;
    font-size: 1.8mm;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    margin-top: .3mm;
    line-height:1.2;
}

.barcode {
    display: block;
    width: {{barcode_width_st}}mm;
    max-width: 92%;
    height: auto;
    max-height: calc({{height_warning}}mm * .80);
    margin: .35mm auto 0;
    object-fit: contain;
}
/* Center the two remaining lines only when ST has no barcode. */
.label.text-only {
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 1mm;
}
.text-only .sku { font-size: 4mm; direction: ltr; overflow: hidden; }
.text-only .description { font-size: 3mm; margin: 0; }
</style>
</head>
<body>
<div class="label{% if not barcode_url %} text-only{% endif %}">
    <div class="sku{% if not barcode_url %} auto-fit-text{% endif %}" data-min-font-mm="1.5">{{ sku }}</div>
    <div class="description{% if not barcode_url %} auto-fit-text{% endif %}" data-min-font-mm="1.4">{{ name }}</div>
    {% if barcode_url %}
    <img class="barcode" src="{{ barcode_url }}">
    {% endif %}
</div>
</body>
</html>

"""


async def render_templates(row, product_dir: Path, browser, photo_data: str = ""):
    sku = val(row, COL_SKU)
    barcode_value = val(row, COL_BARCODE)
    barcode_src = ""
    if barcode_value:
        barcode_src = await asyncio.to_thread(barcode_url, barcode_value)
    context = {
        "sku": sku,
        "name": val(row, COL_NAME),
        "pcs": val(row, COL_PCS),
        "barcode_url": barcode_src,
        "photo_data": photo_data,
        "logo": get_logo_data_uri(),
        "width_warning": 38,
        "height_warning": 25,
        "barcode_width_mr": BARCODE_WIDTH_MR_MM,
        "barcode_width_st": BARCODE_WIDTH_ST_MM,
        "font_drog_normal": font_to_data_uri("DROGM.TTF"),
        "font_drog_bold": font_to_data_uri("DROGB.TTF"),
    }
    for kind, template in (("MR", CARTON_HTML), ("ST", WARNING_HTML)):
        await html_to_pdf(
            Template(template, autoescape=True).render(**context),
            product_dir / f"{safe_name(sku)}_{kind}.pdf",
            browser,
        )


def zip_output_folder(output_root: Path, zip_name: str = "כל_המוצרים") -> Path:
    """
    דוחסת את כל תוכן תיקיית הפלט לקובץ ZIP אחד, ומחזירה את הנתיב אליו.
    """
    zip_path = output_root.parent / f"{zip_name}.zip"

    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in output_root.rglob("*"):
            if file_path.is_file():
                arcname = file_path.relative_to(output_root)
                zf.write(file_path, arcname)

    return zip_path


async def process_excel(
    excel_path: str,
    output_root: str,
    certificate_folder: str = "",
    progress_callback=None,
):
    excel_path = Path(excel_path)
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    checked = await asyncio.to_thread(inspect_excel, excel_path)
    df = checked.df
    valid_row_indexes = checked.indexes
    all_errors = checked.errors
    report_path = (
        write_validation_report(output_root, all_errors) if all_errors else None
    )

    extracted_images_dir = output_root / "_excel_images"
    image_map = await asyncio.to_thread(
        extract_excel_images_by_sku, excel_path, extracted_images_dir
    )
    total = len(valid_row_indexes)
    created_products = 0
    used_folders = {"_excel_images", "שגיאות_נתונים.txt"}

    # ה-ZIP נפתח *מיד* בהתחלה, ונכתב אליו מוצר-מוצר במקום בסוף בבת אחת
    zip_path = output_root.parent / "כל_המוצרים.zip"
    if zip_path.exists():
        zip_path.unlink()

    BROWSER_RECYCLE_EVERY = 150

    async def launch_browser(p):
        return await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        async with async_playwright() as p:
            browser = await launch_browser(p)

            try:
                for progress_index, dataframe_index in enumerate(
                    valid_row_indexes,
                    start=1,
                ):
                    if (
                        progress_index > 1
                        and (progress_index - 1) % BROWSER_RECYCLE_EVERY == 0
                    ):
                        await browser.close()
                        browser = await launch_browser(p)

                    row = df.loc[dataframe_index]
                    sku = val(row, COL_SKU)

                    clean_sku = safe_name(sku)

                    # Avoid overwriting two versions of one SKU in the same ZIP.
                    folder_name = clean_sku
                    counter = 1
                    while folder_name.casefold() in used_folders:
                        counter += 1
                        folder_name = f"{clean_sku}_{counter}"
                    used_folders.add(folder_name.casefold())

                    product_dir = output_root / folder_name
                    product_dir.mkdir(parents=True, exist_ok=True)

                    photo_path = image_map.get(clean_sku)
                    photo_data = (
                        local_file_to_data_uri(str(photo_path)) if photo_path else ""
                    )

                    await render_templates(
                        row, product_dir, browser, photo_data=photo_data
                    )
                    created_products += 1

                    # *** החדש - כותבים את קבצי המוצר הזה ל-ZIP מיד,
                    # ואז מוחקים אותם מהדיסק - לפני שעוברים למוצר הבא ***
                    for file_path in product_dir.rglob("*"):
                        if file_path.is_file():
                            arcname = file_path.relative_to(output_root)
                            zf.write(file_path, arcname)

                    shutil.rmtree(product_dir, ignore_errors=True)

                    if progress_callback:
                        progress_callback(progress_index, total)
            finally:
                await browser.close()

        # תמונות שחולצו מהאקסל - גם אלה נכתבות לזיפ ואז נמחקות
        if extracted_images_dir.exists():
            for file_path in extracted_images_dir.rglob("*"):
                if file_path.is_file():
                    arcname = file_path.relative_to(output_root)
                    zf.write(file_path, arcname)
            shutil.rmtree(extracted_images_dir, ignore_errors=True)

        if report_path and report_path.exists():
            zf.write(report_path, "שגיאות_נתונים.txt")

    shutil.rmtree(output_root, ignore_errors=True)

    return {
        "created_products": created_products,
        "invalid_rows": checked.invalid_rows,
        "error_count": len(all_errors),
        "report_path": report_path,
        "zip_path": zip_path,
    }
