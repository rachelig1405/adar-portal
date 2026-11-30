import { useState } from "react";
import { Zip, ZipPassThrough, strToU8 } from "fflate";

const MAX_BYTES = 195 * 1024;
const IMAGE_EXTENSIONS = /\.(jpe?g|png|webp|bmp|tiff?)$/i;
const ZIP_FILENAME = "COMAX_IMAGES_READY.zip";

async function* walkDirectory(dir, prefix = "") {
  for await (const [name, handle] of dir.entries()) {
    if (handle.kind === "directory") {
      yield* walkDirectory(handle, `${prefix}${name}/`);
    } else if (IMAGE_EXTENSIONS.test(name)) {
      yield { handle, path: `${prefix}${name}` };
    }
  }
}

function toJpegBlob(canvas, quality) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("JPEG encoding failed"))),
      "image/jpeg",
      quality
    );
  });
}

async function jpegUnderLimit(file) {
  // createImageBitmap applies EXIF orientation in supported browsers.
    const bitmap = await createImageBitmap(file, {
    imageOrientation: "from-image"
  });

  const canvas = document.createElement("canvas");

  const ctx = canvas.getContext("2d", {
    alpha: false
  });

  if (!ctx) {
    bitmap.close();
    throw new Error("לא ניתן ליצור משטח ציור");
  }


  try {
    let width = bitmap.width;
    let height = bitmap.height;
    for (let pass = 0; pass < 35; pass += 1) {
      canvas.width = width;
      canvas.height = height;
      // White background for transparent originals.
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, width, height);
      ctx.drawImage(bitmap, 0, 0, width, height);

      let low = 0.20;
      let high = 0.95;
      let bestBlob = null;
      for (let i = 0; i < 8; i += 1) {
        const quality = (low + high) / 2;
        const blob = await toJpegBlob(canvas, quality);
        if (blob.size <= MAX_BYTES) {
          bestBlob = blob;
          low = quality;
        } else {
          high = quality;
        }
      }
      if (bestBlob) return new Uint8Array(await bestBlob.arrayBuffer());

      if (width === 1 && height === 1) break;
      width = Math.max(1, Math.floor(width * 0.85));
      height = Math.max(1, Math.floor(height * 0.85));
    }
    throw new Error("לא ניתן להמיר תמונה לגודל המבוקש");
  } finally {
    bitmap.close();
    canvas.width = 0;
    canvas.height = 0;
  }
}

export default function ComaxImageConverter({ onClose }) {
  const [folder, setFolder] = useState(null);
  const [total, setTotal] = useState(0);
  const [processed, setProcessed] = useState(0);
  const [converted, setConverted] = useState(0);
  const [failed, setFailed] = useState(0);
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState("בחר תיקיית תמונות כדי להתחיל");
  const [error, setError] = useState("");
  const [convertedSources, setConvertedSources] = useState([]);
  const [deleting, setDeleting] = useState(false);
  const [deleteStatus, setDeleteStatus] = useState("");

  const supported = typeof window !== "undefined" &&
    typeof window.showDirectoryPicker === "function" &&
    typeof window.showSaveFilePicker === "function";

  async function chooseFolder() {
    try {
      const handle = await window.showDirectoryPicker({ mode: "read" });
      setFolder(handle);
      setConvertedSources([]);
      setDeleteStatus("");
      setProcessed(0);
      setConverted(0);
      setFailed(0);
      setTotal(0);
      setError("");
      setStatus(`נבחרה תיקייה: ${handle.name}`);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message || "בחירת התיקייה נכשלה");
    }
  }

  async function startConversion() {
    if (!folder || running) return;

    // Must open save picker directly in the click handler, before other async work.
    let fileHandle;
    try {
      fileHandle = await window.showSaveFilePicker({
        suggestedName: ZIP_FILENAME,
        types: [{ description: "ZIP archive", accept: { "application/zip": [".zip"] } }],
      });
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message || "בחירת יעד השמירה נכשלה");
      return;
    }

    setRunning(true);
    setConvertedSources([]);
    setDeleteStatus("");
    setError("");
    setProcessed(0);
    setConverted(0);
    setFailed(0);
    setTotal(0);
    setStatus("סורק תיקיות...");

    let writable;
    try {
      writable = await fileHandle.createWritable();
      const files = [];
      for await (const item of walkDirectory(folder)) files.push(item);
      if (!files.length) throw new Error("לא נמצאו בתיקייה קובצי תמונה נתמכים");
      setTotal(files.length);

      // Each chunk is serialized onto the disk write queue. This avoids
      // building the whole ZIP in memory.
      let writeQueue = Promise.resolve();
      let zipFailure = null;
      let zipFinishedResolve;
      let zipFinishedReject;
      const zipFinished = new Promise((resolve, reject) => {
        zipFinishedResolve = resolve;
        zipFinishedReject = reject;
      });
      const zip = new Zip((err, chunk, final) => {
        if (err) {
          zipFailure = err;
          zipFinishedReject(err);
          return;
        }
        if (chunk?.length) {
          writeQueue = writeQueue.then(() => writable.write(chunk));
          // Prevent unhandled rejections if disk write fails.
          writeQueue.catch((e) => { zipFailure = e; });
        }
        if (final) zipFinishedResolve();
      });

      const failures = [];
      const successfulSources = [];
      const names = new Set();
      let good = 0;
      let bad = 0;
      let done = 0;
      for (const item of files) {
        if (zipFailure) throw zipFailure;
        setStatus(`ממיר: ${item.path}`);
        try {
          const source = await item.handle.getFile();
          const bytes = await jpegUnderLimit(source);
          const base = item.path.replace(/\.[^.\/]+$/, "");
          let zipPath = `${base}.jpg`;
          let n = 2;
          while (names.has(zipPath.toLowerCase())) zipPath = `${base}_${n++}.jpg`;
          names.add(zipPath.toLowerCase());
          const entry = new ZipPassThrough(zipPath);
          zip.add(entry);
          entry.push(bytes, true);
          await writeQueue;
          good += 1;
          successfulSources.push({
          path: item.path,
          size: source.size,
          lastModified: source.lastModified
});
          setConverted(good);
        } catch (e) {
          bad += 1;
          setFailed(bad);
          failures.push(`${item.path}: ${e.message || String(e)}`);
        }
        done += 1;
        setProcessed(done);
      }
      if (failures.length) {
        const report = new ZipPassThrough("_conversion_errors.txt");
        zip.add(report);
        report.push(strToU8(failures.join("\n")), true);
      }
      zip.end();
      await zipFinished;
      await writeQueue;
      await writable.close();
      writable = null;
      setStatus(`הסתיים: ${good} תמונות הומרו, ${bad} שגיאות. ZIP אחד נשמר במחשב.`);
      // רק לאחר שקובץ ה-ZIP נסגר בהצלחה
      setConvertedSources(successfulSources);
    } catch (e) {
      if (writable) await writable.abort().catch(() => {});
      setError(e.message || "תהליך ההמרה נכשל");
      setStatus("ההמרה נכשלה. בדקי את ההודעה ונסי שוב.");
    } finally {
      setRunning(false);
    }
  }

async function deleteConvertedImages() {
  if (!folder || running || deleting || !convertedSources.length) {
    return;
  }

  setDeleting(true);
  setError("");
  setDeleteStatus("");

  try {
    // בקשת הרשאת כתיבה למחיקת קבצים
    const permission = await folder.requestPermission({
      mode: "readwrite"
    });

    if (permission !== "granted") {
      throw new Error("לא ניתנה הרשאה למחיקת תמונות");
    }

    // אישור מפורש לפני המחיקה
    const confirmed = window.confirm(
      `האם למחוק ${convertedSources.length} תמונות מקור?\n\n` +
      `תיקייה: ${folder.name}\n\n` +
      "יימחקו רק התמונות שהומרו ונשמרו ב-ZIP.\n" +
      "הפעולה עלולה להיות בלתי הפיכה."
    );

    if (!confirmed) return;

    let deleted = 0;
    let skipped = 0;
    const remaining = [];

    for (const item of convertedSources) {
      try {
        const parts = item.path.split("/");

        const filename = parts.pop();

        let directory = folder;

        for (const part of parts) {
          directory = await directory.getDirectoryHandle(part);
        }

        const fileHandle = await directory.getFileHandle(filename);
        const currentFile = await fileHandle.getFile();

        // לא מוחקים קובץ שהשתנה מאז ההמרה
        if (
          currentFile.size !== item.size ||
          currentFile.lastModified !== item.lastModified
        ) {
          skipped++;
          remaining.push(item);
          continue;
        }

        await directory.removeEntry(filename);
        deleted++;

      } catch (err) {
        skipped++;
        remaining.push(item);
        console.error("מחיקה נכשלה:", item.path, err);
      }
    }

    setConvertedSources(remaining);

    setDeleteStatus(
      `נמחקו ${deleted} תמונות מקור. ` +
      `${skipped} תמונות לא נמחקו.`
    );

  } catch (err) {
    setError(err.message || "מחיקת התמונות נכשלה");
  } finally {
    setDeleting(false);
  }
}


  const percent = total ? Math.round((processed / total) * 100) : 0;
  return (
   
        <div className="modal-backdrop" dir="rtl">
    <div className="form-window picking-window comax-converter-window">

      <div className="form-header">
        <div>
          <div className="frame-kicker">ADAR Portal</div>
          <strong>ממיר תמונות ל־COMAX</strong>
        </div>

        <button type="button" onClick={onClose}>
          חזרה
        </button>
      </div>
      <div className="comax-converter-content">
      <p>בחירת תיקייה → המרה ל־JPG עד 195KB → שמירת ZIP אחד עם תיקיות המשנה.</p>
      {!supported && (
        <p className="comax-error">הדפדפן הזה אינו תומך בבחירת תיקייה ושמירת ZIP ישירה. פתחי את הפורטל ב־Chrome או Edge עדכני במחשב.</p>
      )}
      <div className="comax-actions">
        <button type="button" disabled={!supported || running} onClick={chooseFolder}>
          📁 בחר תיקייה
        </button>
        <button type="button" disabled={!supported || !folder || running} onClick={startConversion}>
          {running ? "ממיר תמונות..." : "▶ התחל המרה ושמור ZIP אחד"}
        </button>
      </div>
      <p><strong>תיקייה:</strong> {folder?.name || "טרם נבחרה"}</p>
      <progress max={100} value={percent} className="comax-progress" />
      <p>{processed} / {total} קבצים ({percent}%) | הומרו: {converted} | שגיאות: {failed}</p>
      <p aria-live="polite">{status}</p>
       
{convertedSources.length > 0 && !running && (
  <div className="comax-delete-section">
    <p>
      קובץ ה-ZIP נשמר בהצלחה.
      ניתן למחוק {convertedSources.length} תמונות מקור.
    </p>

    <button
      type="button"
      className="comax-delete-button"
      disabled={deleting}
      onClick={deleteConvertedImages}
    >
      {deleting
        ? "מוחק תמונות..."
        : `🗑️ מחק ${convertedSources.length} תמונות מקור`}
    </button>
  </div>
)}

{deleteStatus && (
  <p className="form-message" role="status">
    {deleteStatus}
  </p>
)}

      {error && <p className="comax-error" role="alert">{error}</p>}
      <small>הקבצים נשארים במחשב. אל תסגור או תרענן את הדף במהלך ההמרה. קובצי BMP/TIFF אינם נתמכים בכל הדפדפנים; קובץ שייכשל יירשם בדוח השגיאות בתוך ה־ZIP.</small>
      </div>
       </div>
  </div>
  );
}


